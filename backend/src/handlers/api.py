from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timedelta
from typing import Any

import boto3
from botocore.exceptions import ClientError

from fog_core.catalog import (
    build_train_telemetry_from_catalog,
    find_connecting_trains,
    get_bus_hubs_for_station,
    get_station,
    get_train_with_stops,
    haversine_km,
    search_stations,
    search_trains,
)
from fog_core.engine import evaluate_trip, parse_iso
from fog_core.fare_compare import build_ota_comparison, estimate_train_base_fare
from fog_core.live_sync import sync_train_with_catalog
from fog_core.models import BackupOption, CorridorProbe, Leg2Info, RefundTier, TrainTelemetry
from fog_core.north_india_data import INTERSTATION_LINKS, IST, STATION_META, build_preset_scenarios
from fog_core.store import FogStore

store = FogStore()
sns = boto3.client("sns")
s3_client = boto3.client("s3")
scheduler = boto3.client("scheduler")
lambda_client = boto3.client("lambda")

TOPIC_ARN = os.environ.get("ALERTS_TOPIC_ARN", "")
DECISION_FN_ARN = os.environ.get("DECISION_FN_ARN", "")
DISPATCHER_FN_ARN = os.environ.get("DISPATCHER_FN_ARN", "")
SCHEDULER_ROLE_ARN = os.environ.get("SCHEDULER_ROLE_ARN", "")
SCHEDULER_GROUP = os.environ.get("SCHEDULER_GROUP", "default")
WEB_BUCKET = os.environ.get("WEB_BUCKET", "")
_ASSET_CACHE: dict[str, tuple[str, str]] = {}


def _resp(status: int, body: Any) -> dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "Content-Type,Authorization",
            "Access-Control-Allow-Methods": "GET,POST,DELETE,OPTIONS",
        },
        "body": json.dumps(body, default=str),
    }


def _route_key(interchange: str, dest_city: str) -> str:
    return f"{interchange}-{dest_city}".replace(" ", "_").upper()


def _hydrate_and_evaluate(trip: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    ref = (now or datetime.now(IST)).astimezone(IST)
    t_dict = trip["train"]
    canonical = store.get_train(t_dict["train_no"], t_dict["run_date"])
    if canonical and "train" in canonical:
        t_dict = canonical["train"]

    train = TrainTelemetry.from_dict(t_dict)
    leg2 = Leg2Info.from_dict(trip["leg2"])

    probes_raw = store.list_probes(train.corridor_segment)
    probes = [CorridorProbe.from_dict(p) for p in probes_raw]

    rk = _route_key(train.interchange_station, leg2.destination_city)
    backups_raw = store.get_backups(rk)
    backups = [BackupOption.from_dict(b) for b in backups_raw]

    ev = evaluate_trip(
        trip_id=trip["trip_id"],
        train=train,
        leg2=leg2,
        probes=probes,
        backups=backups,
        mobility_profile=trip.get("mobility_profile", "standard_luggage"),
        now=ref,
        previous_state=trip.get("physical_state"),
        recovery_streak=int(trip.get("recovery_streak", 0)),
    )
    return ev.to_dict()


def _create_cutoff_schedules(trip_id: str, train: dict[str, Any], leg2: dict[str, Any]) -> list[dict[str, str]]:
    """Create real one-shot EventBridge Scheduler at() triggers for pre-boarding & pre-cutoff checks."""
    if not (DECISION_FN_ARN and SCHEDULER_ROLE_ARN):
        return []

    created: list[dict[str, str]] = []
    now = datetime.now(IST)
    candidates: list[tuple[str, datetime]] = []

    board_dt = parse_iso(train["boarding_sched_iso"]) - timedelta(minutes=45)
    if board_dt > now + timedelta(minutes=2) and not train.get("boarded", True):
        candidates.append(("preboard", board_dt))

    for idx, tier in enumerate(leg2.get("refund_tiers", [])):
        cutoff_dt = parse_iso(tier["cutoff_iso"]) - timedelta(minutes=25)
        if cutoff_dt > now + timedelta(minutes=1):
            candidates.append((f"cutoff{idx}", cutoff_dt))
        else:
            # If cutoff is within 25m, schedule an immediate +2m check so Scheduler shows active proof
            soon_dt = now + timedelta(minutes=2)
            if parse_iso(tier["cutoff_iso"]) > now:
                candidates.append((f"cutoff{idx}", soon_dt))

    for kind, run_at in candidates[:2]:
        name = f"fog-{trip_id}-{kind}"[:64]
        at_expr = run_at.astimezone(IST).strftime("%Y-%m-%dT%H:%M:%S")
        try:
            scheduler.create_schedule(
                Name=name,
                GroupName=SCHEDULER_GROUP,
                ScheduleExpression=f"at({at_expr})",
                ScheduleExpressionTimezone="Asia/Kolkata",
                FlexibleTimeWindow={"Mode": "OFF"},
                ActionAfterCompletion="DELETE",
                Target={
                    "Arn": DECISION_FN_ARN,
                    "RoleArn": SCHEDULER_ROLE_ARN,
                    "Input": json.dumps({"source": "eventbridge.scheduler", "trip_id": trip_id, "trigger": kind}),
                },
            )
            created.append({"name": name, "at_ist": at_expr, "trigger": kind})
        except ClientError as exc:
            store.log_event("SCHEDULER_WARN", {"name": name, "error": str(exc)})
    return created


def _delete_trip_schedules(trip_id: str) -> None:
    for kind in ("preboard", "cutoff0", "cutoff1"):
        name = f"fog-{trip_id}-{kind}"[:64]
        try:
            scheduler.delete_schedule(Name=name, GroupName=SCHEDULER_GROUP)
        except ClientError:
            pass


def _maybe_dispatch(trip: dict[str, Any], ev: dict[str, Any], force: bool = False) -> dict[str, Any] | None:
    if not DISPATCHER_FN_ARN:
        return None
    should_alert = force or store.update_trip_evaluation(
        trip_id=trip["trip_id"],
        evaluation=ev,
        recovery_streak=int(trip.get("recovery_streak", 0)),
    )
    if not should_alert:
        return None
    payload = {"trip": trip, "evaluation": ev, "force": force}
    resp = lambda_client.invoke(
        FunctionName=DISPATCHER_FN_ARN,
        InvocationType="RequestResponse" if force else "Event",
        Payload=json.dumps(payload).encode("utf-8"),
    )
    if force and "Payload" in resp:
        return json.loads(resp["Payload"].read().decode("utf-8"))
    return {"dispatched": True, "action": ev["action"]}


def _save_and_init_trip(
    train: dict[str, Any],
    leg2: dict[str, Any],
    probes: list[dict[str, Any]],
    backups: list[dict[str, Any]],
    mobility_profile: str,
    title: str,
    phone_e164: str = "",
    email: str = "",
) -> dict[str, Any]:
    trip_id = uuid.uuid4().hex[:10]
    rk = _route_key(train["interchange_station"], leg2["destination_city"])

    store.put_train(train)
    for p in probes:
        store.put_probe(p)
    if backups:
        store.put_backups(rk, backups)

    schedules = _create_cutoff_schedules(trip_id, train, leg2)

    trip = {
        "trip_id": trip_id,
        "title": title,
        "mobility_profile": mobility_profile,
        "phone_e164": phone_e164,
        "email": email,
        "train": train,
        "leg2": leg2,
        "schedules": schedules,
        "sim_clock_offset_min": 0,
        "recovery_streak": 0,
        "created_at_iso": datetime.now(IST).isoformat(),
    }
    store.put_trip(trip)

    ev = _hydrate_and_evaluate(trip)
    store.update_trip_evaluation(trip_id, ev, 0)
    trip["evaluation"] = ev
    trip["physical_state"] = ev["physical_state"]
    trip["current_action"] = ev["action"]

    store.log_event(
        "TRIP_CREATED",
        {
            "trip_id": trip_id,
            "train_no": train["train_no"],
            "leg2": leg2["service_id"],
            "action": ev["action"],
            "schedules": len(schedules),
        },
    )
    return trip


def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    method = event.get("requestContext", {}).get("http", {}).get("method", "GET")
    path = event.get("rawPath", "/")
    qs = event.get("queryStringParameters") or {}

    if method == "OPTIONS":
        return _resp(200, {"ok": True})

    # Serve built SPA over HTTPS (mobile browsers enforce HTTPS and S3-website is HTTP-only)
    if method == "GET" and WEB_BUCKET and (path == "/" or path.startswith("/assets/")):
        key = "index.html" if path == "/" else path.lstrip("/")
        if ".." in key:
            return _resp(400, {"error": "Invalid asset path"})
        if key != "index.html" and key in _ASSET_CACHE:
            ctype, data = _ASSET_CACHE[key]
            return {
                "statusCode": 200,
                "headers": {
                    "Content-Type": ctype,
                    "Cache-Control": "public, max-age=31536000, immutable",
                },
                "body": data,
            }
        try:
            obj = s3_client.get_object(Bucket=WEB_BUCKET, Key=key)
            data = obj["Body"].read().decode("utf-8")
            ctype = (
                "text/html; charset=utf-8"
                if key.endswith(".html")
                else "application/javascript; charset=utf-8"
                if key.endswith(".js")
                else "text/css; charset=utf-8"
                if key.endswith(".css")
                else "text/plain; charset=utf-8"
            )
            if key != "index.html":
                _ASSET_CACHE[key] = (ctype, data)
            return {
                "statusCode": 200,
                "headers": {
                    "Content-Type": ctype,
                    "Cache-Control": "no-cache" if key == "index.html" else "public, max-age=31536000, immutable",
                },
                "body": data,
            }
        except ClientError:
            return _resp(404, {"error": f"Asset not found: {key}"})

    if method == "GET" and path == "/favicon.ico":
        return {"statusCode": 204, "body": ""}

    try:
        body = json.loads(event["body"]) if event.get("body") else {}
    except Exception:
        return _resp(400, {"error": "Invalid JSON body"})

    if method == "GET" and path == "/health":
        return _resp(
            200,
            {
                "status": "ok",
                "region": os.environ.get("AWS_REGION", "ap-south-1"),
                "table": store.table_name,
                "topic_arn": TOPIC_ARN,
                "scheduler_group": SCHEDULER_GROUP,
                "time_ist": datetime.now(IST).isoformat(),
            },
        )

    if method == "GET" and path == "/catalog/stations":
        q = qs.get("q", "")
        return _resp(200, {"stations": search_stations(q, limit=25)})

    if method == "GET" and path == "/catalog/trains":
        q = qs.get("q", "")
        return _resp(200, {"trains": search_trains(q, limit=25)})

    if method == "GET" and path.startswith("/catalog/trains/"):
        tno = path.split("/")[-1].strip()
        info = get_train_with_stops(tno)
        if not info:
            return _resp(404, {"error": f"Train {tno} not found in catalog"})
        return _resp(200, info)

    if method == "GET" and path == "/catalog/connections":
        fc = qs.get("from_station", "NDLS")
        tc = qs.get("to_station", "")
        return _resp(
            200,
            {
                "from_station": fc.upper(),
                "to_station": tc.upper(),
                "trains": find_connecting_trains(fc, tc, limit=20),
                "bus_hubs": get_bus_hubs_for_station(fc),
            },
        )

    if method == "GET" and path == "/compare/fares":
        fc = (qs.get("from_station") or "NDLS").strip().upper()
        tc = (qs.get("to_station") or "JP").strip().upper()
        to_city = (qs.get("to_city") or tc).strip()
        mode = (qs.get("mode") or "train").strip().lower()
        travel_class = (qs.get("travel_class") or "3A").strip().upper()
        date_str = (qs.get("date") or datetime.now(IST).strftime("%Y-%m-%d")).strip()
        dep_iso = f"{date_str}T22:00:00+05:30"

        st1 = get_station(fc)
        st2 = get_station(tc)
        dist_km = int(
            round(
                haversine_km(
                    st1.get("lat") if st1 else None,
                    st1.get("lon") if st1 else None,
                    st2.get("lat") if st2 else None,
                    st2.get("lon") if st2 else None,
                )
            )
            or 300
        )
        # Rail route is typically ~1.22x straight-line distance
        rail_dist_km = max(80, int(round(dist_km * 1.22)))

        results: list[dict[str, Any]] = []
        if mode == "bus":
            hubs = get_bus_hubs_for_station(fc)
            hub_name = hubs[0]["hub"] if hubs else fc
            bus_templates = [
                ("ZINGBUS-VOLVO", f"Zingbus Maxx Volvo AC ({hub_name} -> {to_city})", "22:30", int(max(450, rail_dist_km * 2.4))),
                ("STATE-RTC-AC", f"State RTC Goldline Volvo ({hub_name} -> {to_city})", "23:15", int(max(380, rail_dist_km * 2.1))),
                ("FLIX-SLEEPER", f"FlixBus / NueGo AC Sleeper ({hub_name} -> {to_city})", "23:55", int(max(520, rail_dist_km * 2.7))),
            ]
            for sid, sname, dep_t, base in bus_templates:
                comp = build_ota_comparison("bus", sid, fc, to_city, base, f"{date_str}T{dep_t}:00+05:30", hub_name)
                results.append(
                    {
                        "service_id": sid,
                        "service_name": sname,
                        "mode": "bus",
                        "dep_time": dep_t,
                        "arr_time": "--:--",
                        "from_station": hub_name,
                        "to_station": to_city,
                        "base_fare_inr": base,
                        "ota_comparison": comp,
                    }
                )
        else:
            conns = find_connecting_trains(fc, tc, limit=12)
            for c in conns:
                base = estimate_train_base_fare(rail_dist_km, c.get("train_type", "Exp"), travel_class)
                comp = build_ota_comparison("train", c["number"], fc, tc, base, dep_iso)
                results.append(
                    {
                        "service_id": c["number"],
                        "service_name": f"{c['number']} {c['name']}",
                        "train_type": c.get("train_type", "Exp"),
                        "travel_class": travel_class,
                        "mode": "train",
                        "dep_time": (c.get("dep_time") or "")[:5],
                        "arr_time": (c.get("arr_time") or "")[:5],
                        "from_station": c.get("dep_station", fc),
                        "to_station": c.get("arr_station", tc),
                        "distance_km": rail_dist_km,
                        "base_fare_inr": base,
                        "ota_comparison": comp,
                    }
                )
            results.sort(key=lambda r: r["ota_comparison"]["lowest_total_inr"])

        return _resp(
            200,
            {
                "from_station": fc,
                "to_station": tc,
                "to_city": to_city,
                "mode": mode,
                "travel_class": travel_class,
                "distance_km": rail_dist_km,
                "services": results,
            },
        )

    if method == "GET" and path == "/live-sync/config":
        cfg = store.get_live_sync_config()
        has_key = bool(cfg.get("api_key") or os.environ.get("EXTERNAL_RAIL_API_KEY"))
        return _resp(
            200,
            {
                "mode": "external_live_api" if has_key else "schedule_clock_sync",
                "api_url": cfg.get("api_url", ""),
                "api_host": cfg.get("api_host", ""),
                "has_api_key": has_key,
                "updated_at_iso": cfg.get("updated_at_iso"),
            },
        )

    if method == "POST" and path == "/live-sync/config":
        api_url = (body.get("api_url") or "").strip()
        api_key = (body.get("api_key") or "").strip()
        api_host = (body.get("api_host") or "").strip()
        store.put_live_sync_config(api_url=api_url, api_key=api_key, api_host=api_host)
        return _resp(200, {"saved": True, "mode": "external_live_api" if (api_url and api_key) else "schedule_clock_sync"})

    if method == "GET" and path == "/scenarios":
        return _resp(
            200,
            {
                "scenarios": list(build_preset_scenarios().values()),
                "stations": STATION_META,
                "interstation_links": [
                    {"from": k[0], "to": k[1], **v} for k, v in INTERSTATION_LINKS.items()
                ],
            },
        )

    if method == "GET" and path == "/trips":
        trips = store.list_trips()
        # Re-hydrate live clock evaluation on read so dead-reckoning is always fresh
        for tr in trips:
            offset = int(tr.get("sim_clock_offset_min", 0))
            sim_now = datetime.now(IST) + timedelta(minutes=offset)
            tr["evaluation"] = _hydrate_and_evaluate(tr, now=sim_now)
        return _resp(200, {"trips": trips})

    if method == "POST" and path == "/trips/from-scenario":
        sc_id = body.get("scenario_id", "silent_fog_trap")
        scenarios = build_preset_scenarios()
        if sc_id not in scenarios:
            return _resp(404, {"error": f"Unknown scenario_id: {sc_id}"})
        sc = scenarios[sc_id]
        trip = _save_and_init_trip(
            train=sc["train"],
            leg2=sc["leg2"],
            probes=sc["probes"],
            backups=sc["backups"],
            mobility_profile=body.get("mobility_profile") or sc["mobility_profile"],
            title=sc["title"],
            phone_e164=body.get("phone_e164", ""),
            email=body.get("email", ""),
        )
        return _resp(201, {"trip": trip})

    if method == "POST" and path == "/trips":
        now = datetime.now(IST).replace(second=0, microsecond=0)
        train_no = str(body.get("train_no", "12301")).strip()
        boarding_station = (body.get("boarding_station") or "").strip().upper()
        interchange = (body.get("interchange_station") or "NDLS").strip().upper()
        dest_city = (body.get("destination_city") or "Chandigarh").strip()
        dest_station = (body.get("destination_station") or "").strip().upper()
        leg2_station = (body.get("leg2_departure_station") or interchange).strip()
        leg2_type = body.get("leg2_type", "bus")

        reported_delay = int(body.get("reported_delay_min", 30))
        stale_min = int(body.get("stale_min", 45))
        fare = int(body.get("ticket_fare_inr", 1350))
        cutoff_in_min = int(body.get("refund_cutoff_in_min", 25))
        refund_amt = int(body.get("recoverable_refund_inr", int(fare * 0.8)))

        # Try hydrating Leg 1 from the real 5,208-train / 417,080-stop Indian Railways catalog
        catalog_train = None
        try:
            catalog_train = build_train_telemetry_from_catalog(
                train_no=train_no,
                boarding_station=boarding_station,
                interchange_station=interchange,
                now_ist=now,
                reported_delay_min=reported_delay,
                staleness_min=stale_min,
                boarded=bool(body.get("boarded", True)),
                assigned_platform=body.get("leg1_platform"),
            )
        except Exception:
            catalog_train = None

        if catalog_train:
            # Optional user override for arrival offset if specified in simulation/custom form
            if "sched_arrival_in_min" in body:
                sched_arr_min = int(body["sched_arrival_in_min"])
                catalog_train["scheduled_arrival_iso"] = (now + timedelta(minutes=sched_arr_min)).isoformat()
            if "next_station_overdue_min" in body:
                overdue_min = int(body["next_station_overdue_min"])
                catalog_train["next_station_sched_iso"] = (now - timedelta(minutes=overdue_min)).isoformat()
            train = catalog_train
            interchange = train["interchange_station"]
        else:
            sched_arr_min = int(body.get("sched_arrival_in_min", 90))
            overdue_min = int(body.get("next_station_overdue_min", reported_delay))
            train = {
                "train_no": train_no,
                "train_name": body.get("train_name", f"Train {train_no}"),
                "run_date": now.strftime("%Y-%m-%d"),
                "corridor_segment": body.get("corridor_segment", f"{boarding_station or 'ORIG'}-{interchange}"),
                "priority_tier": body.get("priority_tier", "EXPRESS"),
                "origin_station": body.get("origin_station", boarding_station or "ORIG"),
                "interchange_station": interchange,
                "boarding_station": boarding_station or "ORIG",
                "boarding_sched_iso": (now + timedelta(minutes=int(body.get("boarding_in_min", -120)))).isoformat(),
                "scheduled_arrival_iso": (now + timedelta(minutes=sched_arr_min)).isoformat(),
                "last_station_code": "PRV",
                "next_station_code": "NXT",
                "next_station_sched_iso": (now - timedelta(minutes=overdue_min)).isoformat(),
                "reported_delay_min": reported_delay,
                "last_api_update_iso": (now - timedelta(minutes=stale_min)).isoformat(),
                "remaining_distance_km": int(body.get("remaining_distance_km", 170)),
                "remaining_slack_min": int(body.get("remaining_slack_min", 30)),
                "assigned_platform": body.get("leg1_platform"),
                "boarded": bool(body.get("boarded", True)),
            }

        # Sync live if external rail API is configured
        live_cfg = store.get_live_sync_config()
        train, _ = sync_train_with_catalog(train, now, live_cfg)

        sched_arr_dt = parse_iso(train["scheduled_arrival_iso"])
        if "leg2_dep_in_min" in body:
            leg2_dep_dt = now + timedelta(minutes=int(body["leg2_dep_in_min"]))
        else:
            leg2_dep_dt = sched_arr_dt + timedelta(minutes=int(body.get("connection_gap_min", 105)))

        leg2_service_id = str(body.get("leg2_service_id") or ("12015" if leg2_type == "train" else "VOLVO-2330"))
        leg2_service_name = body.get("leg2_service_name")
        if not leg2_service_name and leg2_type == "train":
            try:
                l2_info = get_train_with_stops(leg2_service_id)
                if l2_info:
                    leg2_service_name = f"{l2_info['train']['number']} {l2_info['train']['name']}"
            except Exception:
                pass
        if not leg2_service_name:
            leg2_service_name = f"Overnight {leg2_type.title()} to {dest_city}"

        leg2 = {
            "leg2_type": leg2_type,
            "service_id": leg2_service_id,
            "service_name": leg2_service_name,
            "departure_station": leg2_station if leg2_type == "bus" else interchange,
            "destination_city": dest_city,
            "scheduled_dep_iso": leg2_dep_dt.isoformat(),
            "live_delay_min": int(body.get("leg2_live_delay_min", 0)),
            "recoverable_slack_min": 10 if leg2_type == "train" else 0,
            "ticket_fare_inr": fare,
            "ticket_status": body.get("ticket_status", "BUS_FLEX" if leg2_type == "bus" else "CNF"),
            "pnr_linked": bool(body.get("pnr_linked", False)),
            "assigned_platform": body.get("leg2_platform"),
            "refund_tiers": (
                [{"cutoff_iso": (now + timedelta(minutes=cutoff_in_min)).isoformat(), "refund_inr": refund_amt, "label": "Refund Tier Cutoff"}]
                if cutoff_in_min > 0 and refund_amt > 0
                else []
            ),
        }

        # Populate real connecting backup trains from catalog + bus option
        backups: list[dict[str, Any]] = []
        try:
            real_conns = find_connecting_trains(interchange, dest_station, limit=4)
            for idx, c in enumerate(real_conns[:2]):
                backups.append(
                    {
                        "service_id": c["number"],
                        "mode": "train",
                        "service_name": f"{c['number']} {c['name']} ({c['dep_station']} -> {c['arr_station_name']})",
                        "origin_hub": interchange,
                        "dest_city": dest_city,
                        "departure_iso": (leg2_dep_dt + timedelta(minutes=95 + idx * 75)).isoformat(),
                        "fare_inr": int(fare * 0.65),
                        "seats_left": 10 + idx * 4,
                        "burn_rate_per_hr": 2.5,
                        "availability_tag": "CURR_AVBL" if idx == 0 else "RAC",
                        "transfer_from_interchange": f"Same Station {interchange}",
                    }
                )
        except Exception:
            pass

        backups.append(
            {
                "service_id": f"BUS-{dest_city[:3].upper()}-1",
                "mode": "bus",
                "service_name": f"AC Volvo Backup ({leg2_station} -> {dest_city})",
                "origin_hub": leg2_station,
                "dest_city": dest_city,
                "departure_iso": (leg2_dep_dt + timedelta(minutes=75)).isoformat(),
                "fare_inr": int(fare * 0.9),
                "seats_left": int(body.get("backup_seats_left", 7)),
                "burn_rate_per_hr": float(body.get("backup_burn_rate", 5.0)),
                "availability_tag": "VOLVO_AC",
                "transfer_from_interchange": "Night Cab / Metro",
            }
        )

        trip = _save_and_init_trip(
            train=train,
            leg2=leg2,
            probes=[],
            backups=backups,
            mobility_profile=body.get("mobility_profile", "standard_luggage"),
            title=f"{train['train_no']} ({train['boarding_station']}->{interchange}) -> {leg2['service_id']} ({dest_city})",
            phone_e164=body.get("phone_e164", ""),
            email=body.get("email", ""),
        )
        return _resp(201, {"trip": trip})

    # Trip-specific routes
    if path.startswith("/trips/"):
        parts = [p for p in path.split("/") if p]
        if len(parts) < 2:
            return _resp(404, {"error": "Not found"})
        trip_id = parts[1]
        trip = store.get_trip(trip_id)
        if not trip:
            return _resp(404, {"error": "Trip not found"})

        if method == "GET" and len(parts) == 2:
            offset = int(trip.get("sim_clock_offset_min", 0))
            trip["evaluation"] = _hydrate_and_evaluate(trip, now=datetime.now(IST) + timedelta(minutes=offset))
            return _resp(200, {"trip": trip})

        if method == "DELETE" and len(parts) == 2:
            _delete_trip_schedules(trip_id)
            store.table.delete_item(Key={"PK": f"TRIP#{trip_id}", "SK": "META"})
            store.log_event("TRIP_DELETED", {"trip_id": trip_id})
            return _resp(200, {"deleted": trip_id})

        if method == "POST" and len(parts) == 3 and parts[2] == "simulate":
            action = body.get("mutation", "")
            t = store.get_train(trip["train"]["train_no"], trip["train"]["run_date"])
            train = dict(t["train"]) if t and "train" in t else dict(trip["train"])
            offset = int(trip.get("sim_clock_offset_min", 0))
            sim_now = datetime.now(IST) + timedelta(minutes=offset)

            if action == "advance_clock":
                mins = int(body.get("minutes", 20))
                offset += mins
                sim_now = datetime.now(IST) + timedelta(minutes=offset)
                trip["sim_clock_offset_min"] = offset
                store.put_trip(trip)
            elif action == "fog_blackout":
                # Feed freezes while train slips behind schedule
                train["last_api_update_iso"] = (sim_now - timedelta(minutes=80)).isoformat()
                train["next_station_sched_iso"] = (sim_now - timedelta(minutes=110)).isoformat()
                store.put_train(train)
            elif action == "probe_slowdown":
                probe = {
                    "segment": train["corridor_segment"],
                    "probe_train_no": f"12{uuid.uuid4().int % 900 + 100}",
                    "observed_added_delay_min": int(body.get("added_delay_min", 75)),
                    "recorded_at_iso": sim_now.isoformat(),
                }
                store.put_probe(probe)
            elif action == "seat_demand_shock":
                rk = _route_key(train["interchange_station"], trip["leg2"]["destination_city"])
                b_list = store.get_backups(rk)
                for b in b_list:
                    b["seats_left"] = max(1, min(2, b["seats_left"] - 4))
                    b["burn_rate_per_hr"] = round(float(b.get("burn_rate_per_hr", 4.0)) + 8.0, 1)
                store.put_backups(rk, b_list)
            elif action == "train_recovers":
                train["last_api_update_iso"] = sim_now.isoformat()
                train["reported_delay_min"] = max(10, int(train["reported_delay_min"]) - 40)
                train["next_station_sched_iso"] = (sim_now + timedelta(minutes=25)).isoformat()
                store.put_train(train)
                trip["recovery_streak"] = int(trip.get("recovery_streak", 0)) + 1
                store.put_trip(trip)
            elif action == "leg2_delayed":
                trip["leg2"]["live_delay_min"] = int(trip["leg2"].get("live_delay_min", 0)) + 55
                store.put_trip(trip)
            elif action == "assign_platforms":
                train["assigned_platform"] = int(body.get("leg1_platform", 1))
                trip["leg2"]["assigned_platform"] = int(body.get("leg2_platform", 16))
                store.put_train(train)
                store.put_trip(trip)
            elif action == "toggle_pnr_link":
                trip["leg2"]["pnr_linked"] = not bool(trip["leg2"].get("pnr_linked", False))
                store.put_trip(trip)
            else:
                return _resp(400, {"error": f"Unknown simulation mutation: {action}"})

            trip["train"] = train
            ev = _hydrate_and_evaluate(trip, now=sim_now)
            dispatched = _maybe_dispatch(trip, ev, force=False)
            trip["evaluation"] = ev
            trip["physical_state"] = ev["physical_state"]
            trip["current_action"] = ev["action"]
            store.log_event(
                "SIMULATION_STEP",
                {"trip_id": trip_id, "mutation": action, "action": ev["action"], "miss_prob": ev["miss_probability"]},
            )
            return _resp(200, {"trip": trip, "dispatch_triggered": dispatched})

        if method == "POST" and len(parts) == 3 and parts[2] == "test-alert":
            offset = int(trip.get("sim_clock_offset_min", 0))
            ev = _hydrate_and_evaluate(trip, now=datetime.now(IST) + timedelta(minutes=offset))
            res = _maybe_dispatch(trip, ev, force=True)
            return _resp(200, {"dispatch_result": res, "evaluation": ev})

        if method == "POST" and len(parts) == 3 and parts[2] == "sync-now":
            offset = int(trip.get("sim_clock_offset_min", 0))
            sim_now = datetime.now(IST) + timedelta(minutes=offset)
            t = store.get_train(trip["train"]["train_no"], trip["train"]["run_date"])
            train = dict(t["train"]) if t and "train" in t else dict(trip["train"])
            live_cfg = store.get_live_sync_config()
            synced, sync_meta = sync_train_with_catalog(train, sim_now, live_cfg)
            store.put_train(synced)
            trip["train"] = synced
            ev = _hydrate_and_evaluate(trip, now=sim_now)
            _maybe_dispatch(trip, ev, force=False)
            trip["evaluation"] = ev
            trip["physical_state"] = ev["physical_state"]
            trip["current_action"] = ev["action"]
            store.log_event("LIVE_SYNC", sync_meta)
            return _resp(200, {"trip": trip, "sync_meta": sync_meta})

    if method == "POST" and path == "/subscribe":
        email = (body.get("email") or "").strip()
        if not email or "@" not in email:
            return _resp(400, {"error": "Valid email required"})
        sub = sns.subscribe(TopicArn=TOPIC_ARN, Protocol="email", Endpoint=email)
        store.log_event("SNS_EMAIL_SUBSCRIBE", {"email_domain": email.split("@")[-1], "subscription_arn": sub.get("SubscriptionArn")})
        return _resp(200, {"message": "Confirmation email sent via Amazon SNS. Please confirm inside your inbox.", "subscription_arn": sub.get("SubscriptionArn")})

    if method == "GET" and path == "/telemetry":
        events = store.list_events(limit=25)
        trips = store.list_trips()
        trains = store.list_active_trains()
        sms_used = store.get_sms_count()

        schedules: list[dict[str, Any]] = []
        try:
            sched_resp = scheduler.list_schedules(GroupName=SCHEDULER_GROUP, MaxResults=20)
            for s in sched_resp.get("Schedules", []):
                schedules.append(
                    {
                        "name": s["Name"],
                        "arn": s["Arn"],
                        "state": s["State"],
                    }
                )
        except ClientError:
            pass

        topic_attrs: dict[str, Any] = {}
        if TOPIC_ARN:
            try:
                topic_attrs = sns.get_topic_attributes(TopicArn=TOPIC_ARN).get("Attributes", {})
            except ClientError:
                pass

        return _resp(
            200,
            {
                "aws_region": os.environ.get("AWS_REGION", "ap-south-1"),
                "active_trips": len(trips),
                "canonical_trains_dedup": len(trains),
                "active_schedules": schedules,
                "sns_confirmed_subs": int(topic_attrs.get("SubscriptionsConfirmed", 0)),
                "sns_pending_subs": int(topic_attrs.get("SubscriptionsPending", 0)),
                "catalog_summary": {"stations": 8990, "trains": 5208, "stops": 417080},
                "sms_guardrail": {"used": sms_used, "cap": 10},
                "estimated_hackathon_spend_usd": round(0.01 + sms_used * 0.003, 4),
                "credit_budget_usd": 100.0,
                "events": events,
            },
        )

    return _resp(404, {"error": f"Route not found: {method} {path}"})
