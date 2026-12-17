"""
Zero-dependency local dev server for Fog Mode (runs real Lambda handlers + in-memory DynamoDB/SNS/EventBridge).
Usage: python scripts/local_api.py [port]  (default: 8787)
"""
from __future__ import annotations

import json
import os
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "backend" / "src"))
os.environ.setdefault("FOG_TABLE_NAME", "fog-mode-local")
os.environ.setdefault("AWS_REGION", "ap-south-1")
os.environ.setdefault("EVENT_BUS_NAME", "fog-mode-bus-local")
os.environ.setdefault("ALERTS_TOPIC_ARN", "arn:aws:sns:ap-south-1:000000000000:fog-mode-alerts")
os.environ.setdefault("DECISION_FN_ARN", "arn:aws:lambda:ap-south-1:000000000000:function:fog-mode-decision")
os.environ.setdefault("DISPATCHER_FN_ARN", "arn:aws:lambda:ap-south-1:000000000000:function:fog-mode-dispatcher")
os.environ.setdefault("SCHEDULER_ROLE_ARN", "arn:aws:iam::000000000000:role/fog-mode-scheduler")

from fog_core.aws_clients import ClientError
from fog_core.store import FogStore
import handlers.api as api_mod
import handlers.decision as dec_mod
import handlers.dispatcher as disp_mod


class _MemoryTable:
    def __init__(self) -> None:
        self.items: dict[tuple[str, str], dict[str, Any]] = {}

    def put_item(self, Item: dict[str, Any]) -> None:
        self.items[(Item["PK"], Item["SK"])] = dict(Item)

    def get_item(self, Key: dict[str, str]) -> dict[str, Any]:
        item = self.items.get((Key["PK"], Key["SK"]))
        return {"Item": dict(item)} if item else {}

    def delete_item(self, Key: dict[str, str]) -> None:
        self.items.pop((Key["PK"], Key["SK"]), None)

    def update_item(
        self,
        Key: dict[str, str],
        UpdateExpression: str,
        ExpressionAttributeValues: dict[str, Any],
        ConditionExpression: str | None = None,
    ) -> None:
        item = dict(self.items.get((Key["PK"], Key["SK"]), {"PK": Key["PK"], "SK": Key["SK"]}))
        if ConditionExpression and ":sig" in ExpressionAttributeValues and "last_alert_sig" in item:
            if item["last_alert_sig"] == ExpressionAttributeValues[":sig"]:
                raise ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "UpdateItem")
        if ":ev" in ExpressionAttributeValues:
            item["evaluation"] = ExpressionAttributeValues[":ev"]
            item["physical_state"] = ExpressionAttributeValues[":ps"]
            item["current_action"] = ExpressionAttributeValues[":act"]
            item["recovery_streak"] = ExpressionAttributeValues[":rs"]
        if ":laa" in ExpressionAttributeValues:
            item["last_alert_action"] = ExpressionAttributeValues[":laa"]
            item["last_alert_sig"] = ExpressionAttributeValues[":sig"]
            item["last_alert_miss_prob"] = ExpressionAttributeValues[":lmp"]
        if ":cap" in ExpressionAttributeValues:
            cur = int(item.get("sms_sent", 0))
            if cur >= int(ExpressionAttributeValues[":cap"]):
                raise ClientError({"Error": {"Code": "ConditionalCheckFailedException"}}, "UpdateItem")
            item["sms_sent"] = cur + 1
        self.items[(Key["PK"], Key["SK"])] = item

    def query(self, **kwargs: Any) -> dict[str, Any]:
        idx = kwargs.get("IndexName")
        vals = list(self.items.values())
        expr_vals = getattr(kwargs.get("KeyConditionExpression"), "_values", None)
        out: list[dict[str, Any]] = []
        if idx == "GSI1" and expr_vals and len(expr_vals) >= 2:
            target = expr_vals[1]
            out = [i for i in vals if i.get("GSI1PK") == target]
        elif idx == "GSI2" and expr_vals and len(expr_vals) >= 2:
            target = expr_vals[1]
            out = [i for i in vals if i.get("GSI2PK") == target]
            out.sort(key=lambda x: x.get("GSI2SK", ""), reverse=not kwargs.get("ScanIndexForward", True))
        elif expr_vals:
            pk = expr_vals[1]
            prefix = expr_vals[3] if len(expr_vals) >= 4 else None
            out = [i for i in vals if i.get("PK") == pk and (not prefix or i.get("SK", "").startswith(prefix))]
            out.sort(key=lambda x: x.get("SK", ""), reverse=not kwargs.get("ScanIndexForward", True))
        limit = kwargs.get("Limit")
        return {"Items": out[:limit] if limit else out}


class _LocalSns:
    def __init__(self) -> None:
        self.confirmed = 1
        self.pending = 0
        self._seq = 0

    def subscribe(self, **_kwargs: Any) -> dict[str, str]:
        self.pending += 1
        self._seq += 1
        return {"SubscriptionArn": f"local-sub-{self._seq}"}

    def get_topic_attributes(self, **_kwargs: Any) -> dict[str, Any]:
        return {"Attributes": {"SubscriptionsConfirmed": str(self.confirmed), "SubscriptionsPending": str(self.pending)}}

    def publish(self, **_kwargs: Any) -> dict[str, str]:
        self._seq += 1
        return {"MessageId": f"local-sns-{self._seq}"}


class _LocalScheduler:
    def __init__(self) -> None:
        self.schedules: dict[str, dict[str, str]] = {}

    def create_schedule(self, Name: str, **_kwargs: Any) -> None:
        self.schedules[Name] = {"Name": Name, "Arn": f"arn:aws:scheduler:local:schedule/default/{Name}", "State": "ENABLED"}

    def delete_schedule(self, Name: str, **_kwargs: Any) -> None:
        self.schedules.pop(Name, None)

    def list_schedules(self, **_kwargs: Any) -> dict[str, Any]:
        return {"Schedules": list(self.schedules.values())}


class _LocalLambda:
    def invoke(self, FunctionName: str, Payload: bytes, **_kwargs: Any) -> dict[str, Any]:
        if "dispatcher" in FunctionName:
            res = disp_mod.handler(json.loads(Payload.decode("utf-8")), None)
            encoded = json.dumps(res).encode("utf-8")

            class _Payload:
                def read(self) -> bytes:
                    return encoded

            return {"Payload": _Payload()}
        return {}


class _LocalEvents:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    def put_events(self, Entries: list[dict[str, Any]]) -> dict[str, Any]:
        for e in Entries:
            self.events.append(e)
            if e.get("DetailType") == "FogAlertTriggered":
                disp_mod.handler({"detail": json.loads(e["Detail"])}, None)
        return {"FailedEntryCount": 0}


def _wire_local_aws() -> None:
    store = FogStore.__new__(FogStore)
    store.table_name = "fog-mode-local"
    store.ddb = None
    store.table = _MemoryTable()
    local_sns = _LocalSns()
    api_mod.store = store
    dec_mod.store = store
    disp_mod.store = store
    api_mod.sns = local_sns
    disp_mod.sns = local_sns
    dec_mod.events_client = _LocalEvents()
    api_mod.scheduler = _LocalScheduler()
    api_mod.lambda_client = _LocalLambda()


class _Handler(BaseHTTPRequestHandler):
    def _dispatch(self, method: str) -> None:
        parsed = urllib.parse.urlparse(self.path)
        qs = {k: v[0] for k, v in urllib.parse.parse_qs(parsed.query).items()}
        length = int(self.headers.get("Content-Length", "0") or 0)
        raw_body = self.rfile.read(length).decode("utf-8") if length > 0 else ""
        event = {
            "requestContext": {"http": {"method": method}},
            "rawPath": parsed.path,
            "queryStringParameters": qs,
            "headers": {k: v for k, v in self.headers.items()},
            "body": raw_body,
        }
        res = api_mod.handler(event, None)
        self.send_response(int(res.get("statusCode", 200)))
        for k, v in (res.get("headers") or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write((res.get("body") or "{}").encode("utf-8"))

    def do_OPTIONS(self) -> None:
        self._dispatch("OPTIONS")

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_PATCH(self) -> None:
        self._dispatch("PATCH")

    def do_DELETE(self) -> None:
        self._dispatch("DELETE")

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"[local_api] {fmt % args}")


if __name__ == "__main__":
    _wire_local_aws()
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8787
    server = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    print(f"Fog Mode local API listening on http://127.0.0.1:{port}")
    server.serve_forever()
