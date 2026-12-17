from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from typing import Any

from fog_core.aws_clients import get_boto_client
from fog_core.engine import evaluate_trip
from fog_core.models import BackupOption, CorridorProbe, Leg2Info, TrainTelemetry
from fog_core.north_india_data import IST
from fog_core.store import FogStore, from_ddb

store = FogStore()
lambda_client = get_boto_client("lambda")
events_client = get_boto_client("events")
DISPATCHER_FN_ARN = os.environ.get("DISPATCHER_FN_ARN", "")
EVENT_BUS_NAME = os.environ.get("EVENT_BUS_NAME", "")


def _emit_event_bus(detail_type: str, detail: dict[str, Any]) -> bool:
    if not (EVENT_BUS_NAME and events_client):
        return False
    events_client.put_events(
        Entries=[
            {
                "Source": "fogmode.decision",
                "DetailType": detail_type,
                "Detail": json.dumps(detail, default=str),
                "EventBusName": EVENT_BUS_NAME,
            }
        ]
    )
    return True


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
    streak = streak + 1 if ev.get("raw_physical_state") == "SAFE" else 0

    should_alert = store.update_trip_evaluation(trip["trip_id"], ev, streak)
    store.log_trip_decision(trip["trip_id"], ev, trigger_source, dispatched_sns=should_alert)

    # Structured CloudWatch EMF-friendly metric log
    print(
        json.dumps(
            {
                "metric": "fogmode_decision",
                "trip_id": trip["trip_id"],
                "trigger": trigger_source,
                "action": ev["action"],
                "alert_channel": ev["alert_channel"],
                "miss_prob": ev["miss_probability"],
                "alerted": should_alert,
                "wait_regret_inr": ev["ev_wait_vs_act"]["wait_regret_inr"],
                "act_regret_inr": ev["ev_wait_vs_act"]["act_now_regret_inr"],
            }
        )
    )

    if should_alert:
        alert_payload = {
            "trip": trip,
            "evaluation": ev,
            "trigger": trigger_source,
        }
        routed = _emit_event_bus("FogAlertTriggered", alert_payload)
        if not routed and DISPATCHER_FN_ARN and lambda_client:
            lambda_client.invoke(
                FunctionName=DISPATCHER_FN_ARN,
                InvocationType="Event",
                Payload=json.dumps(alert_payload, default=str).encode("utf-8"),
            )

    return {
        "trip_id": trip["trip_id"],
        "action": ev["action"],
        "alert_channel": ev["alert_channel"],
        "alerted": should_alert,
    }


def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    """
    Handles:
    1. EventBridge Scheduler one-shot at() cutoff / platform-lock / stale-recheck / regret-crossover timers
    2. DynamoDB Streams (TRAIN#, PROBE#, BACKUP_CACHE# updates -> GSI1 fan-out, zero Scans)
    3. Auto-emits anonymized CorridorProbe when any tracked train experiences >=15m delay growth
    """
    results: list[dict[str, Any]] = []

    if event.get("source") == "eventbridge.scheduler" and event.get("trip_id"):
        trig = event.get("trigger", "cutoff")
        trip = store.get_trip(event["trip_id"])
        if trip:
            res = _evaluate_and_maybe_alert(trip, f"scheduler:{trig}")
            results.append(res)
            store.log_event("SCHEDULER_CUTOFF_EVAL", {"trigger": trig, **res})
        return {"mode": "scheduler", "results": results}

    seen_trains: set[tuple[str, str]] = set()
    seen_routes: set[str] = set()
    seen_segments: set[str] = set()

    for rec in event.get("Records", []):
        ddb_rec = rec.get("dynamodb", {})
        new_img = ddb_rec.get("NewImage")
        old_img = ddb_rec.get("OldImage") or {}
        if not new_img:
            continue
        etype = new_img.get("entity_type", {}).get("S")
        if etype == "TRAIN":
            pk = new_img["PK"]["S"]
            parts = pk.split("#")
            if len(parts) >= 3:
                seen_trains.add((parts[1], parts[2]))

            new_train = from_ddb(new_img.get("train", {}).get("M", {})) if "train" in new_img else {}
            old_train = from_ddb(old_img.get("train", {}).get("M", {})) if "train" in old_img else {}
            new_delay = int(new_train.get("reported_delay_min", 0) or 0)
            old_delay = int(old_train.get("reported_delay_min", new_delay) or new_delay)
            if old_train and new_delay - old_delay >= 15 and new_train.get("corridor_segment"):
                probe = {
                    "segment": new_train["corridor_segment"],
                    "probe_train_no": new_train.get("train_no", parts[1]),
                    "observed_added_delay_min": min(120, new_delay),
                    "recorded_at_iso": datetime.now(IST).isoformat(),
                }
                store.put_probe(probe, auto_stream=True)
                seen_segments.add(probe["segment"])
                _emit_event_bus("CorridorSlowdownDetected", probe)
        elif etype == "BACKUP_CACHE":
            rk = new_img.get("route_key", {}).get("S")
            if rk:
                seen_routes.add(rk)
        elif etype == "PROBE":
            # Skip self-emitted stream echo (already evaluated via seen_segments above)
            if new_img.get("auto_stream", {}).get("BOOL"):
                continue
            pk = new_img["PK"]["S"]
            seg = pk.replace("CORRIDOR#", "", 1)
            seen_segments.add(seg)

    impacted_trips: dict[str, dict[str, Any]] = {}
    for train_no, run_date in seen_trains:
        for tr in store.list_trips_for_train(train_no, run_date):
            impacted_trips[tr["trip_id"]] = tr

    if seen_routes or seen_segments:
        for tid, tr in store.list_trips_impacted_by_corridor_or_route(seen_segments, seen_routes).items():
            impacted_trips[tid] = tr

    for trip in impacted_trips.values():
        res = _evaluate_and_maybe_alert(trip, "dynamodb.stream")
        results.append(res)

    if results:
        store.log_event("DDB_STREAM_FANOUT", {"evaluated_count": len(results), "results": results})
    return {"mode": "stream", "results": results}
