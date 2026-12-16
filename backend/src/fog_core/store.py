from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from .north_india_data import IST


def to_ddb(obj: Any) -> Any:
    if isinstance(obj, float):
        return Decimal(str(round(obj, 4)))
    if isinstance(obj, dict):
        return {k: to_ddb(v) for k, v in obj.items() if v is not None}
    if isinstance(obj, list):
        return [to_ddb(v) for v in obj]
    return obj


def from_ddb(obj: Any) -> Any:
    if isinstance(obj, Decimal):
        return int(obj) if obj % 1 == 0 else float(obj)
    if isinstance(obj, dict):
        return {k: from_ddb(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [from_ddb(v) for v in obj]
    return obj


class FogStore:
    def __init__(self, table_name: str | None = None) -> None:
        self.table_name = table_name or os.environ["FOG_TABLE_NAME"]
        self.ddb = boto3.resource("dynamodb")
        self.table = self.ddb.Table(self.table_name)

    @staticmethod
    def _ttl_epoch(hours: int = 48) -> int:
        return int((datetime.now(IST) + timedelta(hours=hours)).timestamp())

    # ---- Canonical Train State ----
    def put_train(self, train: dict[str, Any]) -> None:
        key = f"TRAIN#{train['train_no']}#{train['run_date']}"
        item = to_ddb(
            {
                "PK": key,
                "SK": "STATE",
                "entity_type": "TRAIN",
                "train": train,
                "updated_at_iso": datetime.now(IST).isoformat(),
                "TTL": self._ttl_epoch(48),
            }
        )
        self.table.put_item(Item=item)

    def get_train(self, train_no: str, run_date: str) -> dict[str, Any] | None:
        resp = self.table.get_item(Key={"PK": f"TRAIN#{train_no}#{run_date}", "SK": "STATE"})
        item = resp.get("Item")
        return from_ddb(item) if item else None

    def list_active_trains(self) -> list[dict[str, Any]]:
        # Scan is tiny during hackathon (only active trains, deduplicated across all users)
        resp = self.table.scan(
            FilterExpression="entity_type = :t",
            ExpressionAttributeValues={":t": "TRAIN"},
        )
        return [from_ddb(i) for i in resp.get("Items", [])]

    # ---- Corridor Probe Radar ----
    def put_probe(self, probe: dict[str, Any]) -> None:
        seg = probe["segment"]
        ts = probe["recorded_at_iso"]
        item = to_ddb(
            {
                "PK": f"CORRIDOR#{seg}",
                "SK": f"PROBE#{ts}#{probe['probe_train_no']}",
                "entity_type": "PROBE",
                "probe": probe,
                "TTL": self._ttl_epoch(3),
            }
        )
        self.table.put_item(Item=item)

    def list_probes(self, segment: str) -> list[dict[str, Any]]:
        resp = self.table.query(
            KeyConditionExpression=Key("PK").eq(f"CORRIDOR#{segment}") & Key("SK").begins_with("PROBE#"),
            ScanIndexForward=False,
            Limit=10,
        )
        return [from_ddb(i["probe"]) for i in resp.get("Items", [])]

    # ---- Backup Inventory Cache ----
    def put_backups(self, route_key: str, backups: list[dict[str, Any]]) -> None:
        item = to_ddb(
            {
                "PK": f"BACKUP_CACHE#{route_key}",
                "SK": "INVENTORY",
                "entity_type": "BACKUP_CACHE",
                "route_key": route_key,
                "backups": backups,
                "updated_at_iso": datetime.now(IST).isoformat(),
                "TTL": self._ttl_epoch(24),
            }
        )
        self.table.put_item(Item=item)

    def get_backups(self, route_key: str) -> list[dict[str, Any]]:
        resp = self.table.get_item(Key={"PK": f"BACKUP_CACHE#{route_key}", "SK": "INVENTORY"})
        item = resp.get("Item")
        if not item:
            return []
        return from_ddb(item).get("backups", [])

    # ---- Trips + GSI1 Train-to-Trip Fan-out ----
    def put_trip(self, trip: dict[str, Any]) -> None:
        train = trip["train"]
        train_key = f"TRAIN#{train['train_no']}#{train['run_date']}"
        item = to_ddb(
            {
                "PK": f"TRIP#{trip['trip_id']}",
                "SK": "META",
                "GSI1PK": train_key,
                "GSI1SK": f"TRIP#{trip['trip_id']}",
                "entity_type": "TRIP",
                **trip,
                "TTL": self._ttl_epoch(72),
            }
        )
        self.table.put_item(Item=item)

    def get_trip(self, trip_id: str) -> dict[str, Any] | None:
        resp = self.table.get_item(Key={"PK": f"TRIP#{trip_id}", "SK": "META"})
        item = resp.get("Item")
        return from_ddb(item) if item else None

    def list_trips(self) -> list[dict[str, Any]]:
        resp = self.table.scan(
            FilterExpression="entity_type = :t",
            ExpressionAttributeValues={":t": "TRIP"},
        )
        items = [from_ddb(i) for i in resp.get("Items", [])]
        items.sort(key=lambda x: x.get("created_at_iso", ""), reverse=True)
        return items

    def list_trips_for_train(self, train_no: str, run_date: str) -> list[dict[str, Any]]:
        resp = self.table.query(
            IndexName="GSI1",
            KeyConditionExpression=Key("GSI1PK").eq(f"TRAIN#{train_no}#{run_date}"),
        )
        return [from_ddb(i) for i in resp.get("Items", [])]

    def update_trip_evaluation(
        self,
        trip_id: str,
        evaluation: dict[str, Any],
        recovery_streak: int,
    ) -> bool:
        """
        Update trip evaluation and atomically check whether action changed (for idempotent alerting).
        Returns True if an alert dispatch should be triggered.
        """
        existing = self.get_trip(trip_id)
        prev_action = existing.get("last_alert_action") if existing else None
        new_action = evaluation["action"]
        should_alert = bool(evaluation["alert_worthy"]) and (new_action != prev_action)

        update_expr = (
            "SET evaluation = :ev, physical_state = :ps, current_action = :act, "
            "recovery_streak = :rs, updated_at_iso = :ts"
        )
        expr_vals: dict[str, Any] = {
            ":ev": to_ddb(evaluation),
            ":ps": evaluation["physical_state"],
            ":act": new_action,
            ":rs": recovery_streak,
            ":ts": datetime.now(IST).isoformat(),
        }
        if should_alert:
            update_expr += ", last_alert_action = :laa, last_alert_at_iso = :ts"
            expr_vals[":laa"] = new_action

        try:
            if should_alert and prev_action is not None:
                self.table.update_item(
                    Key={"PK": f"TRIP#{trip_id}", "SK": "META"},
                    UpdateExpression=update_expr,
                    ConditionExpression="attribute_not_exists(last_alert_action) OR last_alert_action <> :laa",
                    ExpressionAttributeValues=expr_vals,
                )
            else:
                self.table.update_item(
                    Key={"PK": f"TRIP#{trip_id}", "SK": "META"},
                    UpdateExpression=update_expr,
                    ExpressionAttributeValues=expr_vals,
                )
            return should_alert
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise

    # ---- Audit & Telemetry Log ----
    def log_event(self, kind: str, detail: dict[str, Any]) -> None:
        now_iso = datetime.now(IST).isoformat()
        item = to_ddb(
            {
                "PK": "TELEMETRY#LOG",
                "SK": f"{now_iso}#{kind}",
                "entity_type": "TELEMETRY",
                "kind": kind,
                "detail": detail,
                "created_at_iso": now_iso,
                "TTL": self._ttl_epoch(24),
            }
        )
        self.table.put_item(Item=item)

    def list_events(self, limit: int = 30) -> list[dict[str, Any]]:
        resp = self.table.query(
            KeyConditionExpression=Key("PK").eq("TELEMETRY#LOG"),
            ScanIndexForward=False,
            Limit=limit,
        )
        return [from_ddb(i) for i in resp.get("Items", [])]

    # ---- SMS Guardrail Counter (Credit Protection) ----
    def increment_sms_count_if_under_cap(self, cap: int = 10) -> bool:
        try:
            self.table.update_item(
                Key={"PK": "GUARDRAIL#SMS", "SK": "COUNTER"},
                UpdateExpression="SET sms_sent = if_not_exists(sms_sent, :zero) + :one, updated_at_iso = :ts",
                ConditionExpression="attribute_not_exists(sms_sent) OR sms_sent < :cap",
                ExpressionAttributeValues={
                    ":zero": 0,
                    ":one": 1,
                    ":cap": cap,
                    ":ts": datetime.now(IST).isoformat(),
                },
            )
            return True
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise

    def get_sms_count(self) -> int:
        resp = self.table.get_item(Key={"PK": "GUARDRAIL#SMS", "SK": "COUNTER"})
        item = resp.get("Item")
        return int(item.get("sms_sent", 0)) if item else 0

    # ---- Optional External Live Rail API Config ----
    def put_live_sync_config(self, api_url: str, api_key: str, api_host: str = "") -> None:
        item = to_ddb(
            {
                "PK": "CONFIG#LIVESYNC",
                "SK": "SETTINGS",
                "entity_type": "CONFIG",
                "api_url": api_url.strip(),
                "api_key": api_key.strip(),
                "api_host": api_host.strip(),
                "updated_at_iso": datetime.now(IST).isoformat(),
            }
        )
        self.table.put_item(Item=item)

    def get_live_sync_config(self) -> dict[str, Any]:
        resp = self.table.get_item(Key={"PK": "CONFIG#LIVESYNC", "SK": "SETTINGS"})
        item = resp.get("Item")
        return from_ddb(item) if item else {}
