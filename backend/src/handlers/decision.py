from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from typing import Any

import boto3

from fog_core.engine import evaluate_trip
from fog_core.models import BackupOption, CorridorProbe, Leg2Info, RefundTier, TrainTelemetry
from fog_core.north_india_data import IST
from fog_core.store import FogStore, from_ddb

store = FogStore()
lambda_client = boto3.client("lambda")
DISPATCHER_FN_ARN = os.environ.get("DISPATCHER_FN_ARN", "")


def _evaluate_and_maybe_alert(trip: dict[str, Any], trigger_source: str) -> dict[str, Any]:
    t_raw = trip["train"]
    canonical = store.get_train(t_raw["train_no"], t_raw["run_date"])
    if canonical and "train" in canonical:
        t_raw = canonical["train"]

    train = TrainTelemetry.from_dict(t_raw)
    leg2 = Leg2Info.from_dict(trip["leg2"])

    probes = [CorridorProbe.from_dict(p) for p in store.list_probes(train.corridor_segment)]
    route_key = f"{train.interchange_station}-{leg2.destination_city}".replace(" ", "_").upper()
    backups = [BackupOption.from_dict(b) for b in store.get_backups(route_key)]

    offset = int(trip.get("sim_clock_offset_min", 0))
    sim_now = datetime.now(IST) + timedelta(minutes=offset)

    ev = evaluate_trip(
        trip_id=trip["trip_id"],
        train=train,
        leg2=leg2,
        probes=probes,
        backups=backups,
        mobility_profile=trip.get("mobility_profile", "standard_luggage"),
        now=sim_now,
        previous_state=trip.get("physical_state"),
        recovery_streak=int(trip.get("recovery_streak", 0)),
    ).to_dict()

    streak = int(trip.get("recovery_streak", 0))
    if ev["physical_state"] == "SAFE":
        streak += 1
    else:
        streak = 0

    should_alert = store.update_trip_evaluation(trip["trip_id"], ev, streak)
    if should_alert and DISPATCHER_FN_ARN:
        lambda_client.invoke(
            FunctionName=DISPATCHER_FN_ARN,
            InvocationType="Event",
            Payload=json.dumps({"trip": trip, "evaluation": ev, "trigger": trigger_source}).encode("utf-8"),
        )
    return {"trip_id": trip["trip_id"], "action": ev["action"], "alerted": should_alert}


def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    """
    Handles BOTH:
    1. DynamoDB Streams (TRAIN#, PROBE#, BACKUP_CACHE# updates -> O(1) GSI1 fan-out)
    2. EventBridge Scheduler one-shot at() cutoff timers
    """
    results: list[dict[str, Any]] = []

    # Case 1: EventBridge Scheduler one-shot trigger
    if event.get("source") == "eventbridge.scheduler" and event.get("trip_id"):
        trip = store.get_trip(event["trip_id"])
        if trip:
            res = _evaluate_and_maybe_alert(trip, f"scheduler:{event.get('trigger', 'cutoff')}")
            results.append(res)
            store.log_event("SCHEDULER_CUTOFF_EVAL", res)
        return {"mode": "scheduler", "results": results}

    # Case 2: DynamoDB Streams batch
    seen_trains: set[tuple[str, str]] = set()
    seen_routes: set[str] = set()
    seen_segments: set[str] = set()

    for rec in event.get("Records", []):
        new_img = rec.get("dynamodb", {}).get("NewImage")
        if not new_img:
            continue
        etype = new_img.get("entity_type", {}).get("S")
        if etype == "TRAIN":
            pk = new_img["PK"]["S"]
            parts = pk.split("#")
            if len(parts) >= 3:
                seen_trains.add((parts[1], parts[2]))
        elif etype == "BACKUP_CACHE":
            rk = new_img.get("route_key", {}).get("S")
            if rk:
                seen_routes.add(rk)
        elif etype == "PROBE":
            pk = new_img["PK"]["S"]
            seg = pk.replace("CORRIDOR#", "", 1)
            seen_segments.add(seg)

    impacted_trips: dict[str, dict[str, Any]] = {}
    for train_no, run_date in seen_trains:
        for tr in store.list_trips_for_train(train_no, run_date):
            impacted_trips[tr["trip_id"]] = tr

    if seen_routes or seen_segments:
        for tr in store.list_trips():
            seg = tr["train"]["corridor_segment"]
            rk = f"{tr['train']['interchange_station']}-{tr['leg2']['destination_city']}".replace(" ", "_").upper()
            if seg in seen_segments or rk in seen_routes:
                impacted_trips[tr["trip_id"]] = tr

    for trip in impacted_trips.values():
        res = _evaluate_and_maybe_alert(trip, "dynamodb.stream")
        results.append(res)

    if results:
        store.log_event("DDB_STREAM_FANOUT", {"evaluated_count": len(results), "results": results})
    return {"mode": "stream", "results": results}
