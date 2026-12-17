from __future__ import annotations

import os
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from .aws_clients import ClientError, DdbKey as Key, get_ddb_resource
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


def _mask_phone(phone: str) -> str:
    p = (phone or "").strip()
    if len(p) <= 4:
        return ""
    return f"{p[:3]}••••{p[-4:]}"


def _mask_email(email: str) -> str:
    e = (email or "").strip()
    if "@" not in e:
        return ""
    local, dom = e.split("@", 1)
    return f"{local[:1]}***@{dom}"


def sanitize_trip_for_client(trip: dict[str, Any]) -> dict[str, Any]:
    """Strip raw contact PII before returning trip payloads to unauthenticated browser clients."""
    clean = dict(trip)
    raw_phone = clean.pop("phone_e164", "") or ""
    raw_email = clean.pop("email", "") or ""
    clean["has_phone"] = bool(raw_phone.strip())
    clean["has_email"] = bool(raw_email.strip())
    clean["masked_phone"] = _mask_phone(raw_phone)
    clean["masked_email"] = _mask_email(raw_email)
    return clean


class FogStore:
    def __init__(self, table_name: str | None = None) -> None:
        self.table_name = table_name or os.environ.get("FOG_TABLE_NAME", "fog-mode-local")
        self.ddb = get_ddb_resource()
        self.table = self.ddb.Table(self.table_name) if self.ddb is not None else None

    @staticmethod
    def _ttl_epoch(hours: int = 48) -> int:
        return int((datetime.now(IST) + timedelta(hours=hours)).timestamp())

    def _query_all(self, **kwargs: Any) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        resp = self.table.query(**kwargs)
        items.extend(resp.get("Items", []))
        while "LastEvaluatedKey" in resp:
            kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]
            resp = self.table.query(**kwargs)
            items.extend(resp.get("Items", []))
        return [from_ddb(i) for i in items]

    # ---- Canonical Train State (GSI1PK = ENTITY#TRAIN) ----
    def put_train(self, train: dict[str, Any]) -> None:
        key = f"TRAIN#{train['train_no']}#{train['run_date']}"
        item = to_ddb(
            {
                "PK": key,
                "SK": "STATE",
                "GSI1PK": "ENTITY#TRAIN",
                "GSI1SK": f"{train['train_no']}#{train['run_date']}",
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
        return self._query_all(
            IndexName="GSI1",
            KeyConditionExpression=Key("GSI1PK").eq("ENTITY#TRAIN"),
        )

    # ---- Corridor Probe Radar ----
    def put_probe(self, probe: dict[str, Any], auto_stream: bool = False) -> None:
        seg = probe["segment"]
        ts = probe["recorded_at_iso"]
        item = to_ddb(
            {
                "PK": f"CORRIDOR#{seg}",
                "SK": f"PROBE#{ts}#{probe['probe_train_no']}",
                "entity_type": "PROBE",
                "auto_stream": auto_stream,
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

    # ---- Trips + GSI1 (Train->Trip Fan-out) + GSI2 (Session-scoped listing) ----
    def put_trip(self, trip: dict[str, Any]) -> None:
        train = trip["train"]
        train_key = f"TRAIN#{train['train_no']}#{train['run_date']}"
        session_id = (trip.get("session_id") or "demo-public").strip()
        created_at = trip.get("created_at_iso") or datetime.now(IST).isoformat()
        item = to_ddb(
            {
                "PK": f"TRIP#{trip['trip_id']}",
                "SK": "META",
                "GSI1PK": train_key,
                "GSI1SK": f"TRIP#{trip['trip_id']}",
                "GSI2PK": f"SESSION#{session_id}",
                "GSI2SK": f"{created_at}#{trip['trip_id']}",
                "entity_type": "TRIP",
                **trip,
                "session_id": session_id,
                "TTL": self._ttl_epoch(72),
            }
        )
        self.table.put_item(Item=item)

    def get_trip(self, trip_id: str) -> dict[str, Any] | None:
        resp = self.table.get_item(Key={"PK": f"TRIP#{trip_id}", "SK": "META"})
        item = resp.get("Item")
        return from_ddb(item) if item else None

    def list_trips(self, session_id: str = "demo-public") -> list[dict[str, Any]]:
        sid = (session_id or "demo-public").strip()
        return self._query_all(
            IndexName="GSI2",
            KeyConditionExpression=Key("GSI2PK").eq(f"SESSION#{sid}"),
            ScanIndexForward=False,
        )

    def list_trips_for_train(self, train_no: str, run_date: str) -> list[dict[str, Any]]:
        return self._query_all(
            IndexName="GSI1",
            KeyConditionExpression=Key("GSI1PK").eq(f"TRAIN#{train_no}#{run_date}"),
        )

    def list_trips_impacted_by_corridor_or_route(
        self,
        segments: set[str],
        routes: set[str],
    ) -> dict[str, dict[str, Any]]:
        """Query canonical active trains via GSI1 and fan out via GSI1 train->trips (zero table Scans)."""
        impacted: dict[str, dict[str, Any]] = {}
        if not (segments or routes):
            return impacted
        for tr_item in self.list_active_trains():
            t = tr_item.get("train", {})
            if not t:
                continue
            trips = self.list_trips_for_train(t["train_no"], t["run_date"])
            for trip in trips:
                seg = trip.get("train", {}).get("corridor_segment")
                rk = f"{trip['train']['interchange_station']}-{trip['leg2']['destination_city']}".replace(" ", "_").upper()
                if seg in segments or rk in routes:
                    impacted[trip["trip_id"]] = trip
        return impacted

    @staticmethod
    def _alert_signature(evaluation: dict[str, Any]) -> str:
        action = evaluation["action"]
        seats = int(evaluation.get("total_viable_seats", 99))
        scarcity_tier = "crit2" if seats <= 2 else ("low4" if seats <= 4 else "ok")
        cutoff_min = evaluation.get("minutes_to_cutoff")
        cutoff_tier = "final12" if (cutoff_min is not None and cutoff_min <= 12) else "norm"
        miss_bucket = int(float(evaluation.get("miss_probability", 0)) * 5)  # 20% escalation bands
        return f"{action}:{scarcity_tier}:{cutoff_tier}:{miss_bucket}"

    def update_trip_evaluation(
        self,
        trip_id: str,
        evaluation: dict[str, Any],
        recovery_streak: int,
    ) -> bool:
        """
        Update trip evaluation and atomically check whether an urgent SNS alert should fire.
        Handles both action transitions and material escalations without concurrent race duplicates.
        """
        existing = self.get_trip(trip_id)
        prev_sig = existing.get("last_alert_sig") if existing else None
        prev_action = existing.get("last_alert_action") if existing else None
        new_action = evaluation["action"]
        new_sig = self._alert_signature(evaluation)

        is_urgent = bool(evaluation.get("alert_worthy"))
        action_changed = new_action != prev_action
        # Escalate within the same urgent action only on genuine deterioration (seats<=2, cutoff<=12m, or +20% risk)
        prev_miss = float(existing.get("last_alert_miss_prob", 0.0)) if existing else 0.0
        curr_miss = float(evaluation.get("miss_probability", 0.0))
        material_escalation = (
            new_sig != prev_sig
            and (
                curr_miss - prev_miss >= 0.20
                or int(evaluation.get("total_viable_seats", 99)) <= 2
                or (evaluation.get("minutes_to_cutoff") is not None and int(evaluation["minutes_to_cutoff"]) <= 12)
            )
        )
        should_alert = is_urgent and (prev_action is None or action_changed or material_escalation)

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
            update_expr += ", last_alert_action = :laa, last_alert_sig = :sig, last_alert_miss_prob = :lmp, last_alert_at_iso = :ts"
            expr_vals[":laa"] = new_action
            expr_vals[":sig"] = new_sig
            expr_vals[":lmp"] = to_ddb(curr_miss)

        try:
            if should_alert:
                self.table.update_item(
                    Key={"PK": f"TRIP#{trip_id}", "SK": "META"},
                    UpdateExpression=update_expr,
                    ConditionExpression="attribute_not_exists(last_alert_sig) OR last_alert_sig <> :sig",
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

    # ---- Per-Trip Decision Timeline (Why We Waited / Why We Alerted) ----
    def log_trip_decision(
        self,
        trip_id: str,
        evaluation: dict[str, Any],
        trigger_source: str,
        dispatched_sns: bool,
    ) -> None:
        now_iso = datetime.now(IST).isoformat()
        item = to_ddb(
            {
                "PK": f"TRIP#{trip_id}",
                "SK": f"DECISION#{now_iso}",
                "entity_type": "DECISION_LOG",
                "trip_id": trip_id,
                "created_at_iso": now_iso,
                "trigger_source": trigger_source,
                "action": evaluation["action"],
                "physical_state": evaluation["physical_state"],
                "alert_channel": evaluation.get("alert_channel", "SILENT"),
                "alert_rationale": evaluation.get("alert_rationale", ""),
                "miss_probability": evaluation["miss_probability"],
                "implied_min_delay_min": evaluation["implied_min_delay_min"],
                "dispatched_sns": dispatched_sns,
                "TTL": self._ttl_epoch(48),
            }
        )
        self.table.put_item(Item=item)

    def list_trip_decisions(self, trip_id: str, limit: int = 20) -> list[dict[str, Any]]:
        resp = self.table.query(
            KeyConditionExpression=Key("PK").eq(f"TRIP#{trip_id}") & Key("SK").begins_with("DECISION#"),
            ScanIndexForward=False,
            Limit=limit,
        )
        return [from_ddb(i) for i in resp.get("Items", [])]

    def list_recent_decisions_for_session(self, session_id: str, limit: int = 10) -> list[dict[str, Any]]:
        trips = self.list_trips(session_id)
        out: list[dict[str, Any]] = []
        for t in trips[:5]:
            out.extend(self.list_trip_decisions(t["trip_id"], limit=4))
        out.sort(key=lambda x: x.get("created_at_iso", ""), reverse=True)
        return out[:limit]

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

    def list_recent_decisions_for_session(self, session_id: str, limit: int = 10) -> list[dict[str, Any]]:
        trips = self.list_trips(session_id)
        out: list[dict[str, Any]] = []
        for t in trips[:5]:
            out.extend(self.list_trip_decisions(t["trip_id"], limit=4))
        out.sort(key=lambda x: x.get("created_at_iso", ""), reverse=True)
        return out[:limit]

    # ---- SMS Guardrail Counter (Credit Protection) ----
    def increment_sms_count_if_under_cap(self, cap: int = 20) -> bool:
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
