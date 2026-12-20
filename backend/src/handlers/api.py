from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from fog_core.aws_clients import ClientError, get_boto_client
from fog_core.catalog import (
    build_train_telemetry_from_catalog,
    find_connecting_trains,
    find_connecting_trains_multi_hub,
    get_all_trains_compact,
    get_bus_hubs_for_station,
    get_catalog_stats,
    get_station,
    get_train_with_stops,
    haversine_km,
    resolve_next_departure_dt,
    search_stations,
    search_trains,
)
from fog_core.engine import evaluate_trip, parse_iso
from fog_core.fare_compare import build_ota_comparison, estimate_train_base_fare
from fog_core.live_sync import sync_train_with_catalog, validate_external_api_url
from fog_core.models import BackupOption, CorridorProbe, Leg2Info, TrainTelemetry
from fog_core.north_india_data import INTERSTATION_LINKS, IST, STATION_META, build_preset_scenarios
from fog_core.store import FogStore, sanitize_trip_for_client

store = FogStore()
sns = get_boto_client("sns")
s3_client = get_boto_client("s3")
scheduler = get_boto_client("scheduler")
lambda_client = get_boto_client("lambda")
cognito = get_boto_client("cognito-idp")

TOPIC_ARN = os.environ.get("ALERTS_TOPIC_ARN", "")
COGNITO_USER_POOL_ID = os.environ.get("COGNITO_USER_POOL_ID", "").strip()
COGNITO_CLIENT_ID = os.environ.get("COGNITO_CLIENT_ID", "").strip()
DECISION_FN_ARN = os.environ.get("DECISION_FN_ARN", "")
DISPATCHER_FN_ARN = os.environ.get("DISPATCHER_FN_ARN", "")
SCHEDULER_ROLE_ARN = os.environ.get("SCHEDULER_ROLE_ARN", "")
SCHEDULER_GROUP = os.environ.get("SCHEDULER_GROUP", "default")
EVENT_BUS_NAME = os.environ.get("EVENT_BUS_NAME", "")
WEB_BUCKET = os.environ.get("WEB_BUCKET", "")
ADMIN_API_KEY = os.environ.get("ADMIN_API_KEY", "").strip()
_ASSET_CACHE: dict[str, tuple[str, str]] = {}
_E164_RE = re.compile(r"^\+[1-9]\d{7,14}$")


def _resp(status: int, body: Any) -> dict[str, Any]:
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "Content-Type,Authorization,X-Fog-Session,X-Admin-Key",
            "Access-Control-Allow-Methods": "GET,POST,PATCH,DELETE,OPTIONS",
        },
        "body": json.dumps(body, default=str),
    }


def _header(event: dict[str, Any], name: str) -> str:
    headers = event.get("headers") or {}
    target = name.lower()
    for k, v in headers.items():
        if str(k).lower() == target:
            return str(v or "").strip()
    return ""


def _session_id(event: dict[str, Any]) -> str:
    raw = _header(event, "x-fog-session") or "demo-public"
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "", raw)[:48]
    return cleaned or "demo-public"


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


def _create_cutoff_schedules(
    trip_id: str,
    train: dict[str, Any],
    leg2: dict[str, Any],
    ev: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    """Create one-shot EventBridge Scheduler at() triggers for preboard, cutoff, PF-lock, and stale recheck."""
    if not (DECISION_FN_ARN and SCHEDULER_ROLE_ARN and scheduler):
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
        elif parse_iso(tier["cutoff_iso"]) > now:
            candidates.append((f"cutoff{idx}", now + timedelta(minutes=2)))

    if ev:
        if train.get("assigned_platform") is None:
            pf_check_dt = parse_iso(ev["eta_p50_iso"]) - timedelta(minutes=35)
            if pf_check_dt > now + timedelta(minutes=2):
                candidates.append(("pf_lock", pf_check_dt))
        if ev.get("is_stale"):
            candidates.append(("stale_recheck", now + timedelta(minutes=20)))
        if ev.get("next_decision_check_iso") and not candidates:
            nxt_dt = parse_iso(ev["next_decision_check_iso"])
            if nxt_dt > now + timedelta(minutes=1):
                candidates.append(("regret_check", nxt_dt))

    for kind, run_at in candidates[:4]:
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
    if not scheduler:
        return
    for kind in ("preboard", "cutoff0", "cutoff1", "pf_lock", "stale_recheck", "regret_check"):
        name = f"fog-{trip_id}-{kind}"[:64]
        try:
            scheduler.delete_schedule(Name=name, GroupName=SCHEDULER_GROUP)
        except ClientError:
            pass


def _maybe_dispatch(trip: dict[str, Any], ev: dict[str, Any], force: bool = False, trigger: str = "api") -> dict[str, Any] | None:
    streak = int(trip.get("recovery_streak", 0))
    streak = streak + 1 if ev.get("raw_physical_state") == "SAFE" else 0
    should_alert = store.update_trip_evaluation(
        trip_id=trip["trip_id"],
        evaluation=ev,
        recovery_streak=streak,
    )
    store.log_trip_decision(trip["trip_id"], ev, trigger, dispatched_sns=(should_alert or force))
    if not (force or should_alert) or not DISPATCHER_FN_ARN or not lambda_client:
        return None
    payload = {"trip": trip, "evaluation": ev, "force": force}
    resp = lambda_client.invoke(
        FunctionName=DISPATCHER_FN_ARN,
        InvocationType="RequestResponse" if force else "Event",
        Payload=json.dumps(payload, default=str).encode("utf-8"),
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
    session_id: str,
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

    trip = {
        "trip_id": trip_id,
        "session_id": session_id,
        "title": title,
        "mobility_profile": mobility_profile,
        "phone_e164": phone_e164,
        "email": email,
        "train": train,
        "leg2": leg2,
        "schedules": [],
        "sim_clock_offset_min": 0,
        "recovery_streak": 0,
        "created_at_iso": datetime.now(IST).isoformat(),
    }
    ev = _hydrate_and_evaluate(trip)
    schedules = _create_cutoff_schedules(trip_id, train, leg2, ev)
    trip["schedules"] = schedules
    store.put_trip(trip)
    store.update_trip_evaluation(trip_id, ev, 0)
    store.log_trip_decision(trip_id, ev, "trip_created", dispatched_sns=False)

    trip["evaluation"] = ev
    trip["physical_state"] = ev["physical_state"]
    trip["current_action"] = ev["action"]

    store.log_event(
        "TRIP_CREATED",
        {
            "trip_id": trip_id,
            "session_id": session_id,
            "train_no": train["train_no"],
            "leg2": leg2["service_id"],
            "action": ev["action"],
            "schedules": len(schedules),
        },
    )
    return sanitize_trip_for_client(trip)


def _resolve_leg2_catalog_dep(
    leg2_service_id: str,
    interchange: str,
    sched_arr_dt: datetime,
    fallback_gap_min: int = 105,
) -> tuple[datetime, str | None]:
    """Look up real departure time of a catalog connecting train after Leg 1 arrival."""
    try:
        info = get_train_with_stops(leg2_service_id)
        if info:
            sname = f"{info['train']['number']} {info['train']['name']}"
            from fog_core.catalog import expand_station_codes

            ic_cands = set(expand_station_codes(interchange))
            stop = next((s for s in info["stops"] if s["station_code"] in ic_cands), None)
            dep_str = (stop.get("departure") or stop.get("arrival")) if stop else info["train"].get("departure")
            if dep_str:
                return resolve_next_departure_dt(sched_arr_dt, dep_str, min_offset_min=20), sname
            return sched_arr_dt + timedelta(minutes=fallback_gap_min), sname
    except Exception:
        pass
    return sched_arr_dt + timedelta(minutes=fallback_gap_min), None


def _parse_ticket_text(text: str) -> dict[str, Any]:
    raw = text or ""
    train_match = re.search(r"\b(\d{5})\b", raw)
    train_no = train_match.group(1) if train_match else "12301"

    route_match = re.search(
        r"\b([A-Z]{2,5})\s*(?:→|->|-|/|to)\s*([A-Z]{2,5})\b",
        raw,
        flags=re.IGNORECASE,
    )
    from_station = route_match.group(1).upper() if route_match else ""
    to_station = route_match.group(2).upper() if route_match else ""

    info = get_train_with_stops(train_no)
    if info and info.get("stops"):
        stops = info["stops"]
        if not from_station:
            from_station = stops[0]["station_code"]
        if not to_station:
            to_station = stops[-1]["station_code"]
    from_station = from_station or "HWH"
    to_station = to_station or "NDLS"

    svc_match = re.search(r"\b((?:VOLVO|RSRTC|NUEGO|HRTC|BUS)[-\s]?\d{2,5})\b", raw, re.I)
    service_id = svc_match.group(1).upper().replace(" ", "-") if svc_match else "VOLVO-2330"

    fare_match = re.search(r"(?:₹|rs\.?|inr)\s*([0-9]{2,5}(?:,[0-9]{3})?)", raw, re.I)
    fare_inr = int(fare_match.group(1).replace(",", "")) if fare_match else 1160

    dest_city = "Chandigarh"
    for city in ("Chandigarh", "Jaipur", "Delhi", "New Delhi", "Dehradun", "Amritsar", "Agra", "Patna", "Lucknow", "Varanasi"):
        if re.search(rf"\b{re.escape(city)}\b", raw, re.I):
            dest_city = city
            break

    now_ist = datetime.now(IST).replace(second=0, microsecond=0)
    return {
        "train": {
            "train_no": train_no,
            "boarding_station": from_station,
            "interchange_station": to_station,
            "scheduled_arrival_iso": (now_ist + timedelta(minutes=110)).isoformat(),
        },
        "leg2": {
            "service_id": service_id,
            "destination_city": dest_city,
            "departure_iso": (now_ist + timedelta(minutes=215)).isoformat(),
            "fare_inr": fare_inr,
        },
    }


def _evaluation_to_ui_fields(trip: dict[str, Any], ev: dict[str, Any]) -> dict[str, Any]:
    train = trip.get("train") or {}
    leg2 = trip.get("leg2") or {}
    sched_arr = parse_iso(train.get("scheduled_arrival_iso") or ev.get("eta_p50_iso"))
    eta_p50 = parse_iso(ev.get("eta_p50_iso") or train.get("scheduled_arrival_iso"))
    dep_l2 = parse_iso(leg2.get("scheduled_dep_iso") or leg2.get("departure_iso"))
    delay_min = max(0, int(train.get("reported_delay_min") or round((eta_p50 - sched_arr).total_seconds() / 60)))
    buffer_min = int(round(ev.get("p50_buffer_min") if ev.get("p50_buffer_min") is not None else (dep_l2 - eta_p50).total_seconds() / 60))
    miss_prob = float(ev.get("miss_probability") or 0.0)
    risk_pct = max(0, min(99, int(round(miss_prob * 100))))
    state = str(ev.get("physical_state") or "TIGHT").upper()
    if buffer_min < 0 or state == "BROKEN":
        risk_level = "MISSED" if buffer_min < 0 else "HIGH"
    elif state == "AT_RISK" or risk_pct >= 65 or buffer_min < 35:
        risk_level = "HIGH"
    elif state == "TIGHT" or risk_pct >= 25 or buffer_min < 75:
        risk_level = "TIGHT"
    else:
        risk_level = "LOW"
    cutoff_iso = ev.get("next_cutoff_iso") or (dep_l2 - timedelta(minutes=30)).isoformat()
    refundable = int(ev.get("next_cutoff_refund_inr") or leg2.get("ticket_fare_inr") or leg2.get("fare_inr") or 1160)
    return {
        "expected_arrival_iso": eta_p50.isoformat(),
        "delay_minutes": delay_min,
        "buffer_minutes": buffer_min,
        "risk_level": risk_level,
        "risk_pct": risk_pct,
        "refund_cutoff_iso": cutoff_iso,
        "refundable_inr": refundable,
    }


def _serve_spa_asset(path: str) -> dict[str, Any]:
    key = "index.html" if (path == "/" or path.startswith("/s/")) else path.lstrip("/")
    if ".." in key:
        return _resp(400, {"error": "Invalid asset path"})
    if key != "index.html" and key in _ASSET_CACHE:
        cached = _ASSET_CACHE[key]
        ctype, data, is_b64 = cached if len(cached) == 3 else (cached[0], cached[1], False)
        return {
            "statusCode": 200,
            "isBase64Encoded": is_b64,
            "headers": {"Content-Type": ctype, "Cache-Control": "public, max-age=31536000, immutable"},
            "body": data,
        }
    if not s3_client:
        return _resp(404, {"error": "S3 client unavailable"})
    try:
        obj = s3_client.get_object(Bucket=WEB_BUCKET, Key=key)
        raw_bytes = obj["Body"].read()
        is_binary = key.endswith((".wasm", ".png", ".jpg", ".jpeg", ".webp", ".woff2", ".ico"))
        data = base64.b64encode(raw_bytes).decode("ascii") if is_binary else raw_bytes.decode("utf-8")
        ctype = (
            "text/html; charset=utf-8"
            if key.endswith(".html")
            else "application/javascript; charset=utf-8"
            if key.endswith((".js", ".mjs"))
            else "text/css; charset=utf-8"
            if key.endswith(".css")
            else "application/wasm"
            if key.endswith(".wasm")
            else "image/svg+xml"
            if key.endswith(".svg")
            else "image/jpeg"
            if key.endswith((".jpg", ".jpeg"))
            else "image/png"
            if key.endswith(".png")
            else "application/octet-stream"
            if is_binary
            else "text/plain; charset=utf-8"
        )
        if key != "index.html":
            _ASSET_CACHE[key] = (ctype, data, is_binary)
        return {
            "statusCode": 200,
            "isBase64Encoded": is_binary,
            "headers": {
                "Content-Type": ctype,
                "Cache-Control": "no-cache" if key == "index.html" else "public, max-age=31536000, immutable",
            },
            "body": data,
        }
    except ClientError:
        return _resp(404, {"error": f"Asset not found: {key}"})


def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    method = event.get("requestContext", {}).get("http", {}).get("method", "GET")
    path = event.get("rawPath", "/")
    qs = event.get("queryStringParameters") or {}
    session_id = _session_id(event)

    if method == "OPTIONS":
        return _resp(200, {"ok": True})

    # Serve built SPA over HTTPS (mobile browsers enforce HTTPS and S3-website is HTTP-only)
    if method == "GET" and WEB_BUCKET and (path == "/" or path.startswith("/assets/") or path.startswith("/s/")):
        return _serve_spa_asset(path)

    if method == "GET" and path == "/favicon.ico":
        return {"statusCode": 204, "body": ""}

    raw_body = event.get("body") or ""
    if event.get("isBase64Encoded") and isinstance(raw_body, str):
        try:
            raw_body = base64.b64decode(raw_body).decode("utf-8", errors="ignore")
        except Exception:
            raw_body = ""

    if method == "POST" and path == "/tickets/parse":
        parsed_note = ""
        filename = "ticket.png"
        try:
            jbody = json.loads(raw_body) if raw_body.strip().startswith("{") else {}
            parsed_note = str(jbody.get("note") or jbody.get("text") or "")
            filename = str(jbody.get("filename") or filename)
        except Exception:
            jbody = {}
        parsed = _parse_ticket_text(f"{filename}\n{parsed_note or raw_body[:1200]}")
        return _resp(200, {"source_file": filename, "engine": "catalog-parser", "note": parsed_note, "parsed": parsed})

    try:
        body = json.loads(raw_body) if raw_body else {}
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
                "event_bus_name": EVENT_BUS_NAME,
                "scheduler_group": SCHEDULER_GROUP,
                "catalog": get_catalog_stats(),
                "time_ist": datetime.now(IST).isoformat(),
            },
        )

    if method == "POST" and path == "/auth/send-otp":
        email = str(body.get("email") or "").strip().lower()
        if email:
            if "@" not in email or "." not in email.split("@")[-1] or len(email) > 254:
                return _resp(400, {"error": "Please enter a valid email address."})
            local_part, dom = email.split("@", 1)
            masked_email = f"{local_part[:2]}{'•' * max(2, len(local_part) - 2)}@{dom}"
            if cognito and COGNITO_USER_POOL_ID and COGNITO_CLIENT_ID:
                try:
                    try:
                        cognito.admin_get_user(UserPoolId=COGNITO_USER_POOL_ID, Username=email)
                    except ClientError as exc:
                        if exc.response.get("Error", {}).get("Code") != "UserNotFoundException":
                            raise
                        cognito.admin_create_user(
                            UserPoolId=COGNITO_USER_POOL_ID,
                            Username=email,
                            UserAttributes=[
                                {"Name": "email", "Value": email},
                                {"Name": "email_verified", "Value": "true"},
                            ],
                            MessageAction="SUPPRESS",
                        )
                        cognito.admin_set_user_password(
                            UserPoolId=COGNITO_USER_POOL_ID,
                            Username=email,
                            Password=f"Fog_{secrets.token_urlsafe(18)}9A!",
                            Permanent=True,
                        )
                    auth_resp = cognito.initiate_auth(
                        ClientId=COGNITO_CLIENT_ID,
                        AuthFlow="USER_AUTH",
                        AuthParameters={"USERNAME": email, "PREFERRED_CHALLENGE": "EMAIL_OTP"},
                    )
                    cog_session = auth_resp.get("Session") or ""
                    expires_epoch = int(time.time()) + 600
                    if store.table:
                        store.table.put_item(
                            Item={
                                "PK": f"EOTP#{email}",
                                "SK": "META",
                                "entity_type": "EOTP",
                                "cognito_session": cog_session,
                                "expires_epoch": expires_epoch,
                                "TTL": expires_epoch,
                            }
                        )
                    return _resp(
                        200,
                        {
                            "sent": True,
                            "mode": "email",
                            "delivery": "cognito-email",
                            "email": email,
                            "masked_email": masked_email,
                            "expires_in_sec": 600,
                            "message": f"Real-time verification code sent to {email}. Check your inbox (and spam folder).",
                        },
                    )
                except ClientError as exc:
                    code = exc.response.get("Error", {}).get("Code", "")
                    msg = exc.response.get("Error", {}).get("Message", str(exc))
                    if code == "LimitExceededException":
                        return _resp(429, {"error": "Daily email OTP limit reached for now. Please try Guest mode or retry shortly."})
                    return _resp(400, {"error": f"Could not send OTP email ({code}): {msg}"})

            # Fallback local preview when Cognito env vars are absent (unit tests / local dev)
            otp_code = f"{secrets.randbelow(900000) + 100000}"
            otp_hash = hashlib.sha256(f"{email}:{otp_code}".encode()).hexdigest()
            expires_epoch = int(time.time()) + 600
            if store.table:
                store.table.put_item(
                    Item={
                        "PK": f"EOTP#{email}",
                        "SK": "META",
                        "entity_type": "EOTP",
                        "otp_hash": otp_hash,
                        "attempts": 0,
                        "expires_epoch": expires_epoch,
                        "TTL": expires_epoch,
                    }
                )
            return _resp(
                200,
                {
                    "sent": True,
                    "mode": "email",
                    "delivery": "local-preview",
                    "email": email,
                    "masked_email": masked_email,
                    "expires_in_sec": 600,
                    "otp": otp_code,
                },
            )

        raw_digits = "".join(ch for ch in str(body.get("phone") or "") if ch.isdigit())
        digits = raw_digits[-10:] if len(raw_digits) >= 10 else raw_digits
        if len(digits) != 10:
            return _resp(400, {"error": "Please enter a valid email address or 10-digit mobile number."})
        otp_code = f"{secrets.randbelow(900000) + 100000}"
        otp_hash = hashlib.sha256(f"{digits}:{otp_code}".encode()).hexdigest()
        expires_epoch = int(time.time()) + 600
        if store.table:
            store.table.put_item(
                Item={
                    "PK": f"OTP#{digits}",
                    "SK": "META",
                    "entity_type": "OTP",
                    "otp_hash": otp_hash,
                    "attempts": 0,
                    "expires_epoch": expires_epoch,
                    "TTL": expires_epoch,
                }
            )
        masked = f"+91 ••••• {digits[-4:]}"
        return _resp(
            200,
            {
                "sent": True,
                "mode": "phone",
                "phone": digits,
                "masked_phone": masked,
                "expires_in_sec": 600,
                "otp": otp_code,
            },
        )

    if method == "POST" and path == "/auth/verify-otp":
        email = str(body.get("email") or "").strip().lower()
        otp_in = "".join(ch for ch in str(body.get("otp") or "") if ch.isdigit())
        if email:
            if "@" not in email or len(otp_in) < 6 or len(otp_in) > 8:
                return _resp(400, {"error": "Enter your email address and verification code."})
            if not store.table:
                return _resp(503, {"error": "OTP service temporarily unavailable."})
            rec = store.table.get_item(Key={"PK": f"EOTP#{email}", "SK": "META"}).get("Item")
            if not rec:
                return _resp(400, {"error": "Verification code expired or not requested yet. Please resend."})
            if int(rec.get("expires_epoch", 0)) < int(time.time()):
                store.table.delete_item(Key={"PK": f"EOTP#{email}", "SK": "META"})
                return _resp(400, {"error": "Verification code expired. Please request a new one."})
            local_part, dom = email.split("@", 1)
            masked_email = f"{local_part[:2]}{'•' * max(2, len(local_part) - 2)}@{dom}"
            if rec.get("cognito_session") and cognito and COGNITO_CLIENT_ID:
                try:
                    chal_resp = cognito.respond_to_auth_challenge(
                        ClientId=COGNITO_CLIENT_ID,
                        ChallengeName="EMAIL_OTP",
                        Session=str(rec["cognito_session"]),
                        ChallengeResponses={"USERNAME": email, "EMAIL_OTP_CODE": otp_in},
                    )
                    if not chal_resp.get("AuthenticationResult"):
                        return _resp(400, {"error": "Verification did not complete. Please try again."})
                except ClientError as exc:
                    code = exc.response.get("Error", {}).get("Code", "")
                    if code == "CodeMismatchException":
                        return _resp(400, {"error": "Incorrect verification code. Please check your inbox."})
                    if code == "ExpiredCodeException":
                        return _resp(400, {"error": "Code expired. Click Resend Code to get a fresh email."})
                    return _resp(400, {"error": f"Verification failed ({code})."})
            else:
                attempts = int(rec.get("attempts", 0))
                if attempts >= 5:
                    return _resp(429, {"error": "Too many incorrect attempts. Please resend code."})
                expected_hash = str(rec.get("otp_hash") or "")
                given_hash = hashlib.sha256(f"{email}:{otp_in}".encode()).hexdigest()
                if not hmac.compare_digest(expected_hash, given_hash):
                    rec["attempts"] = attempts + 1
                    store.table.put_item(Item=rec)
                    return _resp(400, {"error": "Incorrect verification code."})
            store.table.delete_item(Key={"PK": f"EOTP#{email}", "SK": "META"})
            acct_session = f"u_{hashlib.sha256(f'fogmode-email:{email}'.encode()).hexdigest()[:16]}"
            return _resp(
                200,
                {
                    "verified": True,
                    "email": email,
                    "masked_email": masked_email,
                    "session_id": acct_session,
                },
            )

        raw_digits = "".join(ch for ch in str(body.get("phone") or "") if ch.isdigit())
        digits = raw_digits[-10:] if len(raw_digits) >= 10 else raw_digits
        if len(digits) != 10 or len(otp_in) != 6:
            return _resp(400, {"error": "Enter your 10-digit mobile number and 6-digit OTP."})
        if not store.table:
            return _resp(503, {"error": "OTP service temporarily unavailable."})
        rec = store.table.get_item(Key={"PK": f"OTP#{digits}", "SK": "META"}).get("Item")
        if not rec:
            return _resp(400, {"error": "OTP expired or not requested yet. Please resend OTP."})
        if int(rec.get("expires_epoch", 0)) < int(time.time()):
            store.table.delete_item(Key={"PK": f"OTP#{digits}", "SK": "META"})
            return _resp(400, {"error": "OTP has expired. Please request a new code."})
        attempts = int(rec.get("attempts", 0))
        if attempts >= 5:
            return _resp(429, {"error": "Too many incorrect attempts. Please request a new OTP."})
        expected_hash = str(rec.get("otp_hash") or "")
        given_hash = hashlib.sha256(f"{digits}:{otp_in}".encode()).hexdigest()
        if not hmac.compare_digest(expected_hash, given_hash):
            rec["attempts"] = attempts + 1
            store.table.put_item(Item=rec)
            return _resp(400, {"error": "Incorrect OTP. Please double-check the 6 digits."})
        store.table.delete_item(Key={"PK": f"OTP#{digits}", "SK": "META"})
        acct_session = f"u_{hashlib.sha256(f'fogmode-v1:{digits}'.encode()).hexdigest()[:16]}"
        return _resp(
            200,
            {
                "verified": True,
                "phone": digits,
                "masked_phone": f"+91 ••••• {digits[-4:]}",
                "session_id": acct_session,
            },
        )

    if method == "GET" and path == "/catalog/stations":
        q = qs.get("q", "")
        try:
            st_lim = max(1, min(300, int(qs.get("limit") or 60)))
        except (TypeError, ValueError):
            st_lim = 60
        return _resp(200, {"stations": search_stations(q, limit=st_lim)})

    if method == "GET" and path == "/catalog/index":
        rows = get_all_trains_compact()
        return {
            "statusCode": 200,
            "headers": {
                "Content-Type": "application/json",
                "Cache-Control": "public, max-age=3600",
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Headers": "Content-Type,Authorization,X-Fog-Session,X-Admin-Key",
                "Access-Control-Allow-Methods": "GET,POST,PATCH,DELETE,OPTIONS",
            },
            "body": json.dumps({"count": len(rows), "trains": rows}, separators=(",", ":")),
        }

    if method == "GET" and path == "/catalog/trains":
        q = qs.get("q", "")
        try:
            tr_lim = max(1, min(500, int(qs.get("limit") or 120)))
        except (TypeError, ValueError):
            tr_lim = 120
        return _resp(200, {"trains": search_trains(q, limit=tr_lim), "catalog": get_catalog_stats()})

    if method == "GET" and path.startswith("/catalog/trains/"):
        tno = path.split("/")[-1].strip()
        info = get_train_with_stops(tno)
        if not info:
            return _resp(404, {"error": f"Train {tno} not found in catalog"})
        return _resp(200, info)

    if method == "GET" and path == "/catalog/connections":
        fc = qs.get("from_station", "NDLS")
        tc = qs.get("to_station", "")
        after_hhmm = (qs.get("after_hhmm") or "").strip()
        return _resp(
            200,
            {
                "from_station": fc.upper(),
                "to_station": tc.upper(),
                "trains": find_connecting_trains_multi_hub(fc, tc, limit=25, after_hhmm=after_hhmm),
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
        after_hhmm = (qs.get("after_hhmm") or "").strip()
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
            conns = find_connecting_trains(fc, tc, limit=16, after_hhmm=after_hhmm)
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
        if ADMIN_API_KEY and _header(event, "x-admin-key") != ADMIN_API_KEY:
            return _resp(403, {"error": "Admin key required to update global live-sync feed."})
        api_url = (body.get("api_url") or "").strip()
        ok, err_msg = validate_external_api_url(api_url)
        if not ok:
            return _resp(400, {"error": err_msg})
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
        trips = store.list_trips(session_id)
        sanitized: list[dict[str, Any]] = []
        for tr in trips:
            offset = int(tr.get("sim_clock_offset_min", 0))
            sim_now = datetime.now(IST) + timedelta(minutes=offset)
            tr["evaluation"] = _hydrate_and_evaluate(tr, now=sim_now)
            sanitized.append(sanitize_trip_for_client(tr))
        return _resp(200, {"trips": sanitized})

    if method == "POST" and path == "/trips/from-scenario":
        sc_id = body.get("scenario_id", "silent_fog_trap")
        if sc_id == "backup_sellout_amber":
            sc_id = "burn_rate_cliff"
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
            session_id=session_id,
            phone_e164=body.get("phone_e164", ""),
            email=body.get("email", ""),
        )
        return _resp(201, {"trip": trip})

    if method == "POST" and path == "/trips":
        now = datetime.now(IST).replace(second=0, microsecond=0)
        train_in = body.get("train") if isinstance(body.get("train"), dict) else {}
        leg2_in = body.get("leg2") if isinstance(body.get("leg2"), dict) else {}

        train_no = str(body.get("train_no") or train_in.get("train_no") or "12301").strip()
        boarding_station = str(body.get("boarding_station") or train_in.get("boarding_station") or "").strip().upper()
        interchange = str(body.get("interchange_station") or train_in.get("interchange_station") or "").strip().upper()
        if not interchange or not boarding_station:
            try:
                tinfo = get_train_with_stops(train_no)
            except Exception:
                tinfo = None
            if tinfo and tinfo.get("stops"):
                stops = tinfo["stops"]
                if not boarding_station:
                    boarding_station = str(stops[0].get("station_code") or "ORIG").upper()
                if not interchange:
                    interchange = str(stops[-1].get("station_code") or "NDLS").upper()
                    if len(stops) >= 2 and interchange == boarding_station:
                        interchange = str(stops[-1].get("station_code") or "NDLS").upper()
            interchange = interchange or "NDLS"

        dest_station = str(body.get("destination_station") or leg2_in.get("destination_station") or "").strip().upper()
        dest_st_obj = get_station(dest_station) if dest_station else None
        raw_dest_city = str(body.get("destination_city") or leg2_in.get("destination_city") or "").strip()
        dest_city = raw_dest_city or (dest_st_obj["name"] if dest_st_obj else (dest_station or "Chandigarh"))
        leg2_station = str(body.get("leg2_departure_station") or leg2_in.get("departure_station") or interchange).strip()
        leg2_service_id = str(body.get("leg2_service_id") or leg2_in.get("service_id") or "").strip()
        leg2_type = str(body.get("leg2_type") or leg2_in.get("leg2_type") or ("train" if leg2_service_id.isdigit() and 4 <= len(leg2_service_id) <= 5 else "bus")).strip().lower()
        if not leg2_service_id:
            leg2_service_id = "12015" if leg2_type == "train" else "VOLVO-2330"

        phone_e164 = (body.get("phone_e164") or "").strip()
        if phone_e164 and not _E164_RE.match(phone_e164):
            return _resp(400, {"error": "Phone number must be E.164 format, e.g. +919876543210"})

        reported_delay = max(0, int(body.get("reported_delay_min", 25)))
        stale_min = max(0, int(body.get("stale_min", 30)))
        raw_fare = body.get("ticket_fare_inr") if body.get("ticket_fare_inr") is not None else leg2_in.get("fare_inr", leg2_in.get("ticket_fare_inr", 1350))
        fare = max(0, int(raw_fare or 1350))
        cutoff_in_min = int(body.get("refund_cutoff_in_min", 25))
        refund_amt = max(0, int(body.get("recoverable_refund_inr", int(fare * 0.8))))
        leg1_pf = int(body["leg1_platform"]) if body.get("leg1_platform") not in (None, "") else None
        leg2_pf = int(body["leg2_platform"]) if body.get("leg2_platform") not in (None, "") else None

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
                assigned_platform=leg1_pf,
            )
        except Exception:
            catalog_train = None

        if catalog_train:
            if "sched_arrival_in_min" in body:
                catalog_train["scheduled_arrival_iso"] = (now + timedelta(minutes=int(body["sched_arrival_in_min"]))).isoformat()
            if "next_station_overdue_min" in body:
                catalog_train["next_station_sched_iso"] = (now - timedelta(minutes=int(body["next_station_overdue_min"]))).isoformat()
            train = catalog_train
            interchange = train["interchange_station"]
        else:
            # Arbitrary unlisted train fallback grounded with real station coordinates
            b_st = get_station(boarding_station) if boarding_station else None
            i_st = get_station(interchange) if interchange else None
            real_km = int(
                round(
                    haversine_km(
                        b_st.get("lat") if b_st else None,
                        b_st.get("lon") if b_st else None,
                        i_st.get("lat") if i_st else None,
                        i_st.get("lon") if i_st else None,
                    )
                )
                or int(body.get("remaining_distance_km", 170))
            )
            sched_arr_min = int(body.get("sched_arrival_in_min", 95))
            overdue_min = int(body.get("next_station_overdue_min", reported_delay))
            b_code = boarding_station or "ORIG"
            train = {
                "train_no": train_no,
                "train_name": body.get("train_name", f"Train {train_no}"),
                "run_date": now.strftime("%Y-%m-%d"),
                "corridor_segment": body.get("corridor_segment", f"{b_code}-{interchange}"),
                "priority_tier": body.get("priority_tier", "EXPRESS"),
                "origin_station": body.get("origin_station", b_code),
                "interchange_station": interchange,
                "boarding_station": b_code,
                "boarding_sched_iso": (now + timedelta(minutes=int(body.get("boarding_in_min", -120)))).isoformat(),
                "scheduled_arrival_iso": (now + timedelta(minutes=sched_arr_min)).isoformat(),
                "last_station_code": b_code,
                "next_station_code": interchange,
                "next_station_sched_iso": (now - timedelta(minutes=overdue_min)).isoformat(),
                "reported_delay_min": reported_delay,
                "last_api_update_iso": (now - timedelta(minutes=stale_min)).isoformat(),
                "remaining_distance_km": max(20, min(350, real_km)),
                "remaining_slack_min": int(body.get("remaining_slack_min", 30)),
                "assigned_platform": leg1_pf,
                "boarded": bool(body.get("boarded", True)),
                "crowd_level": body.get("crowd_level", "normal"),
            }

        live_cfg = store.get_live_sync_config()
        train, _ = sync_train_with_catalog(train, now, live_cfg)

        sched_arr_dt = parse_iso(train["scheduled_arrival_iso"])
        leg2_service_name = body.get("leg2_service_name") or leg2_in.get("service_name")

        if "leg2_dep_in_min" in body:
            leg2_dep_dt = now + timedelta(minutes=int(body["leg2_dep_in_min"]))
        elif "connection_gap_min" in body:
            leg2_dep_dt = sched_arr_dt + timedelta(minutes=int(body["connection_gap_min"]))
        elif leg2_type == "train":
            leg2_dep_dt, resolved_name = _resolve_leg2_catalog_dep(leg2_service_id, interchange, sched_arr_dt)
            if resolved_name and not leg2_service_name:
                leg2_service_name = resolved_name
        else:
            leg2_dep_dt = sched_arr_dt + timedelta(minutes=105)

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
            "assigned_platform": leg2_pf,
            "refund_tiers": (
                [{"cutoff_iso": (now + timedelta(minutes=cutoff_in_min)).isoformat(), "refund_inr": refund_amt, "label": "Refund Tier Cutoff"}]
                if cutoff_in_min > 0 and refund_amt > 0
                else []
            ),
        }

        # Populate real connecting backup trains departing AFTER Train 1 arrives (cyclic time window!)
        backups: list[dict[str, Any]] = []
        try:
            arr_hhmm = sched_arr_dt.strftime("%H:%M:%S")
            real_conns = find_connecting_trains_multi_hub(interchange, dest_station, limit=8, after_hhmm=arr_hhmm)
            seen_ids = {leg2_service_id}
            st_ic = get_station(interchange)
            st_dst = get_station(dest_station)
            dist_km = int(
                round(
                    haversine_km(
                        st_ic.get("lat") if st_ic else None,
                        st_ic.get("lon") if st_ic else None,
                        st_dst.get("lat") if st_dst else None,
                        st_dst.get("lon") if st_dst else None,
                    )
                    * 1.22
                )
                or 280
            )
            for c in real_conns:
                if c["number"] in seen_ids:
                    continue
                seen_ids.add(c["number"])
                dep_dt = resolve_next_departure_dt(sched_arr_dt, c.get("dep_time"), min_offset_min=45)
                est_fare = estimate_train_base_fare(dist_km, c.get("train_type", "Exp"), "3A")
                dep_hub = c.get("dep_station", interchange)
                backups.append(
                    {
                        "service_id": c["number"],
                        "mode": "train",
                        "service_name": f"{c['number']} {c['name']} ({dep_hub} -> {c['arr_station_name']})",
                        "origin_hub": dep_hub,
                        "dest_city": dest_city,
                        "departure_iso": dep_dt.isoformat(),
                        "fare_inr": est_fare,
                        "seats_left": 10 if not c.get("is_sibling_hub") else 14,
                        "burn_rate_per_hr": 2.5,
                        "availability_tag": "CURR_AVBL" if not c.get("is_sibling_hub") else "SIBLING_HUB",
                        "transfer_from_interchange": f"Same Station {interchange}" if dep_hub == interchange else f"City Hub Transfer -> {dep_hub}",
                    }
                )
                if len(backups) >= 3:
                    break
        except Exception:
            pass

        bus_hubs = get_bus_hubs_for_station(interchange)
        hub_primary = leg2_station if leg2_type == "bus" else (bus_hubs[0]["hub"] if bus_hubs else f"{interchange} ISBT")
        hub_secondary = bus_hubs[1]["hub"] if len(bus_hubs) > 1 else hub_primary
        bus_fleet = [
            (
                f"ZING-{dest_city[:3].upper()}-1",
                f"Zingbus Maxx Volvo AC ({hub_primary} -> {dest_city})",
                hub_primary,
                185,
                max(490, int(fare * 0.92)),
                int(body.get("backup_seats_left", 7)),
                float(body.get("backup_burn_rate", 5.0)),
                "VOLVO_AC",
                "Night Cab / Metro",
            ),
            (
                f"RTC-{dest_city[:3].upper()}-2",
                f"State RTC Goldline Volvo ({hub_secondary} -> {dest_city})",
                hub_secondary,
                225,
                max(420, int(fare * 0.82)),
                9,
                3.5,
                "GOVT_VOLVO",
                "Direct ISBT Bay",
            ),
            (
                f"FLIX-{dest_city[:3].upper()}-3",
                f"NueGo / FlixBus Electric AC Sleeper ({hub_primary} -> {dest_city})",
                hub_primary,
                270,
                max(550, int(fare * 1.05)),
                11,
                2.5,
                "AC_SLEEPER",
                "24x7 Lounge Pickup",
            ),
        ]
        for b_id, b_name, b_hub, b_off, b_fare, b_seats, b_burn, b_tag, b_xfer in bus_fleet:
            backups.append(
                {
                    "service_id": b_id,
                    "mode": "bus",
                    "service_name": b_name,
                    "origin_hub": b_hub,
                    "dest_city": dest_city,
                    "departure_iso": (sched_arr_dt + timedelta(minutes=b_off)).isoformat(),
                    "fare_inr": b_fare,
                    "seats_left": b_seats,
                    "burn_rate_per_hr": b_burn,
                    "availability_tag": b_tag,
                    "transfer_from_interchange": b_xfer,
                }
            )

        trip = _save_and_init_trip(
            train=train,
            leg2=leg2,
            probes=[],
            backups=backups,
            mobility_profile=body.get("mobility_profile", "standard_luggage"),
            title=f"{train['train_no']} ({train['boarding_station']}->{interchange}) -> {leg2['service_id']} ({dest_city})",
            session_id=session_id,
            phone_e164=phone_e164,
            email=(body.get("email") or "").strip(),
        )
        return _resp(201, {"trip": trip})

    if path.startswith("/trips/"):
        parts = [p for p in path.split("/") if p]
        if len(parts) < 2:
            return _resp(404, {"error": "Not found"})
        trip_id = parts[1]
        trip = store.get_trip(trip_id)
        if not trip or (trip.get("session_id") or "demo-public") != session_id:
            return _resp(404, {"error": "Trip not found"})

        if method == "GET" and len(parts) == 2:
            offset = int(trip.get("sim_clock_offset_min", 0))
            trip["evaluation"] = _hydrate_and_evaluate(trip, now=datetime.now(IST) + timedelta(minutes=offset))
            return _resp(200, {"trip": sanitize_trip_for_client(trip)})

        if method == "GET" and len(parts) == 3 and parts[2] == "decisions":
            return _resp(200, {"decisions": store.list_trip_decisions(trip_id)})

        if method == "DELETE" and len(parts) == 2:
            _delete_trip_schedules(trip_id)
            store.table.delete_item(Key={"PK": f"TRIP#{trip_id}", "SK": "META"})
            store.log_event("TRIP_DELETED", {"trip_id": trip_id, "session_id": session_id})
            return _resp(200, {"deleted": trip_id})

        if method == "PATCH" and len(parts) == 3 and parts[2] == "context":
            t = store.get_train(trip["train"]["train_no"], trip["train"]["run_date"])
            train = dict(t["train"]) if t and "train" in t else dict(trip["train"])
            offset = int(trip.get("sim_clock_offset_min", 0))
            sim_now = datetime.now(IST) + timedelta(minutes=offset)

            if "leg1_platform" in body:
                val = body["leg1_platform"]
                train["assigned_platform"] = int(val) if val not in (None, "") else None
            if "leg2_platform" in body:
                val = body["leg2_platform"]
                trip["leg2"]["assigned_platform"] = int(val) if val not in (None, "") else None
            if "mobility_profile" in body:
                trip["mobility_profile"] = str(body["mobility_profile"])
            if "crowd_level" in body:
                train["crowd_level"] = "heavy" if body["crowd_level"] == "heavy" else "normal"
            if "boarded" in body:
                train["boarded"] = bool(body["boarded"])
            if "checkin_delay_min" in body and body["checkin_delay_min"] not in (None, ""):
                obs_delay = max(0, int(body["checkin_delay_min"]))
                train["reported_delay_min"] = obs_delay
                train["last_api_update_iso"] = sim_now.isoformat()
                if body.get("checkin_station_code"):
                    train["last_station_code"] = str(body["checkin_station_code"]).strip().upper()
                store.put_probe(
                    {
                        "segment": train["corridor_segment"],
                        "probe_train_no": train["train_no"],
                        "observed_added_delay_min": min(120, obs_delay),
                        "recorded_at_iso": sim_now.isoformat(),
                    }
                )

            store.put_train(train)
            trip["train"] = train
            store.put_trip(trip)
            ev = _hydrate_and_evaluate(trip, now=sim_now)
            dispatched = _maybe_dispatch(trip, ev, force=False, trigger="user_context_update")
            trip["evaluation"] = ev
            trip["physical_state"] = ev["physical_state"]
            trip["current_action"] = ev["action"]
            return _resp(200, {"trip": sanitize_trip_for_client(trip), "dispatch_triggered": dispatched})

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
            dispatched = _maybe_dispatch(trip, ev, force=False, trigger=f"sim:{action}")
            trip["evaluation"] = ev
            trip["physical_state"] = ev["physical_state"]
            trip["current_action"] = ev["action"]
            store.log_event(
                "SIMULATION_STEP",
                {"trip_id": trip_id, "mutation": action, "action": ev["action"], "miss_prob": ev["miss_probability"]},
            )
            return _resp(200, {"trip": sanitize_trip_for_client(trip), "dispatch_triggered": dispatched})

        if method == "POST" and len(parts) == 3 and parts[2] == "evaluate":
            offset = int(trip.get("sim_clock_offset_min", 0))
            sim_now = datetime.now(IST) + timedelta(minutes=offset)
            t = store.get_train(trip["train"]["train_no"], trip["train"]["run_date"])
            train = dict(t["train"]) if t and "train" in t else dict(trip["train"])
            if "delay_minutes" in body and body["delay_minutes"] not in (None, ""):
                new_delay = max(0, int(body["delay_minutes"]))
                train["reported_delay_min"] = new_delay
                train["last_api_update_iso"] = sim_now.isoformat()
                store.put_train(train)
                trip["train"] = train
                store.put_trip(trip)
            ev = _hydrate_and_evaluate(trip, now=sim_now)
            _maybe_dispatch(trip, ev, force=False, trigger="manual_evaluate")
            trip["evaluation"] = ev
            trip["physical_state"] = ev["physical_state"]
            trip["current_action"] = ev["action"]
            ui_ev = _evaluation_to_ui_fields(trip, ev)
            return _resp(200, {"evaluation": {**ev, **ui_ev}, "trip": sanitize_trip_for_client(trip)})

        if method == "GET" and len(parts) == 3 and parts[2] == "backups":
            offset = int(trip.get("sim_clock_offset_min", 0))
            sim_now = datetime.now(IST) + timedelta(minutes=offset)
            ev = _hydrate_and_evaluate(trip, now=sim_now)
            dest = trip["leg2"].get("destination_city") or "Destination"
            formatted: list[dict[str, Any]] = []
            for idx, b in enumerate(ev.get("viable_backups") or []):
                dep_iso = b.get("departure_iso")
                arr_iso = (parse_iso(dep_iso) + timedelta(hours=4, minutes=15)).isoformat() if dep_iso else None
                sid = str(b.get("service_id") or f"bk-{idx+1}")
                mode_b = str(b.get("mode") or "bus").lower()
                safety = b.get("recommended_safety") or b.get("availability_tag") or f"Backup -> {dest}"
                tag_label = "Safe After Delay" if safety == "SAFE_POST_P90" else ("Tight Transfer" if safety == "FEASIBLE_TIGHT" else str(safety).replace("_", " "))
                formatted.append(
                    {
                        "id": sid,
                        "type": "train" if mode_b == "train" else "bus",
                        "operator": "Indian Railways" if mode_b == "train" else f"Volvo / AC Coach ({b.get('origin_hub') or trip['train'].get('interchange_station')})",
                        "service": b.get("service_name") or sid,
                        "departs": dep_iso,
                        "arrives": arr_iso,
                        "fare_inr": int(b.get("fare_inr") or 980),
                        "seats": int(b.get("seats_left") or 6),
                        "tag": tag_label,
                        "miss_prob": b.get("miss_probability"),
                        "transfer_note": b.get("transfer_from_interchange"),
                        "ota_comparison": b.get("ota_comparison"),
                    }
                )
            return _resp(200, {"trip_id": trip_id, "backups": formatted, "evaluation": {**ev, **_evaluation_to_ui_fields(trip, ev)}})

        if method == "POST" and len(parts) == 3 and parts[2] == "share":
            token = secrets.token_urlsafe(8)
            expires_at = (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat()
            host = _header(event, "host")
            proto = _header(event, "x-forwarded-proto") or "https"
            share_base = f"{proto}://{host}" if host else ""
            record = {
                "PK": f"SHARE#{token}",
                "SK": "META",
                "token": token,
                "trip_id": trip_id,
                "expires_at": expires_at,
                "share_url": f"{share_base}/s/{token}" if share_base else f"/s/{token}",
                "public_summary": {
                    "train_no": trip["train"]["train_no"],
                    "route": f"{trip['train']['boarding_station']} -> {trip['train']['interchange_station']}",
                    "destination": trip["leg2"]["destination_city"],
                },
            }
            if store.table:
                store.table.put_item(Item=record)
            return _resp(200, {k: v for k, v in record.items() if k not in ("PK", "SK")})

        if method == "POST" and len(parts) == 3 and parts[2] == "test-alert":
            offset = int(trip.get("sim_clock_offset_min", 0))
            ev = _hydrate_and_evaluate(trip, now=datetime.now(IST) + timedelta(minutes=offset))
            res = _maybe_dispatch(trip, ev, force=True, trigger="manual_test_alert")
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
            _maybe_dispatch(trip, ev, force=False, trigger="manual_live_sync")
            trip["evaluation"] = ev
            trip["physical_state"] = ev["physical_state"]
            trip["current_action"] = ev["action"]
            store.log_event("LIVE_SYNC", sync_meta)
            return _resp(200, {"trip": sanitize_trip_for_client(trip), "sync_meta": sync_meta})

    if method == "GET" and path.startswith("/share/"):
        token = path.split("/")[-1].strip()
        if not token or not store.table:
            return _resp(404, {"error": "Share link not found"})
        item = store.table.get_item(Key={"PK": f"SHARE#{token}", "SK": "META"}).get("Item")
        if not item:
            return _resp(404, {"error": "Share link not found"})
        exp = item.get("expires_at")
        if exp and datetime.now(timezone.utc) > datetime.fromisoformat(str(exp)):
            return _resp(410, {"error": "Share link expired"})
        return _resp(200, {k: v for k, v in item.items() if k not in ("PK", "SK")})

    if method == "POST" and path == "/alerts/wakeup-call":
        trip_id = str(body.get("trip_id") or "")
        trip = store.get_trip(trip_id) if trip_id else None
        train_no = (trip or {}).get("train", {}).get("train_no", "12301")
        dest = (trip or {}).get("leg2", {}).get("destination_city", "Chandigarh")
        lang_code = str(body.get("lang") or "en")
        cutoff = str(body.get("cutoff_iso") or "refund cutoff")
        refundable = int(body.get("refundable_inr") or 1160)
        lead_min = int(body.get("lead_minutes") or 30)
        script = (
            f"फोग मोड अलर्ट: ट्रेन {train_no} से {dest} कनेक्शन के लिए रिफंड कटऑफ {cutoff} पर है। ₹{refundable} बचाने के लिए अभी जांचें।"
            if lang_code == "hi"
            else f"Fog Mode alert: Train {train_no} to {dest} has a refund cutoff at {cutoff}. Check backup rides to protect ₹{refundable}."
        )
        return _resp(
            200,
            {
                "ok": True,
                "engine": "local-fallback",
                "connect_status": "skipped-demo",
                "script": script,
                "audio_mp3_b64": None,
                "lead_minutes": lead_min,
            },
        )

    if method == "POST" and path == "/subscribe":
        email = (body.get("email") or "").strip()
        if not email or "@" not in email or len(email) > 254:
            return _resp(400, {"error": "Valid email required"})
        if not (sns and TOPIC_ARN):
            store.log_event("SNS_EMAIL_SUBSCRIBE", {"email_domain": email.split("@")[-1], "session_id": session_id, "subscription_arn": "local-preview"})
            return _resp(200, {"message": "Subscribed locally (configure AWS SNS topic ARN to deliver live emails).", "subscription_arn": "local-preview"})
        sub = sns.subscribe(
            TopicArn=TOPIC_ARN,
            Protocol="email",
            Endpoint=email,
            Attributes={"FilterPolicy": json.dumps({"session_id": [session_id]})},
        )
        store.log_event(
            "SNS_EMAIL_SUBSCRIBE",
            {"email_domain": email.split("@")[-1], "session_id": session_id, "subscription_arn": sub.get("SubscriptionArn")},
        )
        return _resp(
            200,
            {
                "message": "Confirmation email sent via Amazon SNS (isolated to your browser session). Please confirm inside your inbox.",
                "subscription_arn": sub.get("SubscriptionArn"),
            },
        )

    if method == "GET" and path == "/telemetry":
        events = store.list_events(limit=25)
        trips = store.list_trips(session_id)
        trains = store.list_active_trains()
        sms_used = store.get_sms_count()

        schedules: list[dict[str, Any]] = []
        if scheduler:
            try:
                sched_resp = scheduler.list_schedules(GroupName=SCHEDULER_GROUP, MaxResults=25)
                trip_ids = {t["trip_id"] for t in trips}
                for s in sched_resp.get("Schedules", []):
                    parts = s["Name"].split("-")
                    if len(parts) >= 2 and parts[1] in trip_ids:
                        schedules.append({"name": s["Name"], "arn": s["Arn"], "state": s["State"]})
            except ClientError:
                pass

        topic_attrs: dict[str, Any] = {}
        if TOPIC_ARN and sns:
            try:
                topic_attrs = sns.get_topic_attributes(TopicArn=TOPIC_ARN).get("Attributes", {})
            except ClientError:
                pass

        return _resp(
            200,
            {
                "aws_region": os.environ.get("AWS_REGION", "ap-south-1"),
                "session_id": session_id,
                "active_trips": len(trips),
                "canonical_trains_dedup": len(trains),
                "event_bus_name": EVENT_BUS_NAME or "direct-invoke",
                "active_schedules": schedules,
                "sns_confirmed_subs": int(topic_attrs.get("SubscriptionsConfirmed", 0)),
                "sns_pending_subs": int(topic_attrs.get("SubscriptionsPending", 0)),
                "catalog_summary": get_catalog_stats(),
                "sms_guardrail": {"used": sms_used, "cap": 20},
                "estimated_hackathon_spend_usd": round(0.01 + sms_used * 0.003, 4),
                "credit_budget_usd": 100.0,
                "events": events,
            },
        )

    return _resp(404, {"error": f"Route not found: {method} {path}"})
