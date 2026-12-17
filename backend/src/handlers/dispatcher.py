from __future__ import annotations

import json
import os
import re
from typing import Any

from fog_core.aws_clients import get_boto_client
from fog_core.store import FogStore

store = FogStore()
sns = get_boto_client("sns")
TOPIC_ARN = os.environ.get("ALERTS_TOPIC_ARN", "")
_E164_RE = re.compile(r"^\+[1-9]\d{7,14}$")


def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    """
    Publishes concise, actionable Fog Mode alerts via Amazon SNS:
    - Accepts BOTH EventBridge Custom Bus envelopes (event.detail) and direct invokes.
    - Attaches session_id MessageAttribute so SNS FilterPolicy isolates alerts per subscriber.
    - Validates E.164 phone numbers and enforces SMS budget cap before Transactional SMS publish.
    """
    payload = event.get("detail") if isinstance(event.get("detail"), dict) else event
    trip = payload.get("trip", {})
    ev = payload.get("evaluation", {})
    action = ev.get("action", "WATCH_CLOSELY")
    trip_id = trip.get("trip_id", "unknown")
    session_id = (trip.get("session_id") or "demo-public").strip()

    subject = f"[Fog Mode: {action}] {trip.get('title', 'Trip Update')}"[:99]
    lines = [
        f"FOG MODE DECISION: {action} ({ev.get('physical_state')})",
        f"Headline: {ev.get('headline')}",
        f"Alert Rationale: {ev.get('alert_rationale', '')}",
        "",
        f"Miss Probability: {int(float(ev.get('miss_probability', 0)) * 100)}%",
        f"Leg 1 Delay: Reported +{ev.get('reported_delay_min')}m | Wall-Clock Implied +{ev.get('implied_min_delay_min')}m (Feed {ev.get('staleness_min')}m old)",
        f"ETA Band: P10 {ev.get('eta_p10_iso', '')[11:16]} | P50 {ev.get('eta_p50_iso', '')[11:16]} | P90 {ev.get('eta_p90_iso', '')[11:16]} IST",
        f"Transfer ({ev.get('transfer_regime')}): {ev.get('transfer_min_min')}-{ev.get('transfer_max_min')}m",
        f"Recoverable Leg 2 Refund: Rs.{ev.get('recoverable_refund_inr', 0)}",
        "",
        "Why:",
        *[f"  - {item}" for item in ev.get("explanation", [])],
        "",
        f"2G SMS Summary: {ev.get('sms_payload')}",
    ]
    message_text = "\n".join(lines)

    topic_msg_id = None
    if TOPIC_ARN and sns:
        pub = sns.publish(
            TopicArn=TOPIC_ARN,
            Subject=subject,
            Message=message_text,
            MessageAttributes={
                "action": {"DataType": "String", "StringValue": action},
                "trip_id": {"DataType": "String", "StringValue": trip_id},
                "session_id": {"DataType": "String", "StringValue": session_id},
            },
        )
        topic_msg_id = pub.get("MessageId")

    sms_msg_id = None
    sms_status = "skipped_non_critical"
    phone = (trip.get("phone_e164") or "").strip()
    is_critical = action in ("ACT_BEFORE_CUTOFF", "ACT_SCARCITY", "RECOVER_NOW", "PREBOARD_TDR_RESCUE")
    if phone and not _E164_RE.match(phone):
        sms_status = "invalid_e164_skipped"
    elif phone and (is_critical or payload.get("force")):
        if sns and store.increment_sms_count_if_under_cap(cap=20):
            sms_resp = sns.publish(
                PhoneNumber=phone,
                Message=ev.get("sms_payload", subject)[:318],
                MessageAttributes={
                    "AWS.SNS.SMS.SMSType": {"DataType": "String", "StringValue": "Transactional"},
                },
            )
            sms_msg_id = sms_resp.get("MessageId")
            sms_status = "sent"
        else:
            sms_status = "cap_reached_credit_protected"

    store.log_event(
        "SNS_ALERT_DISPATCHED",
        {
            "trip_id": trip_id,
            "session_id": session_id,
            "action": action,
            "sns_topic_message_id": topic_msg_id,
            "sms_status": sms_status,
            "sms_message_id": sms_msg_id,
        },
    )
    print(json.dumps({"metric": "fogmode_sns_dispatch", "trip_id": trip_id, "action": action, "sms_status": sms_status}))
    return {
        "trip_id": trip_id,
        "action": action,
        "sns_topic_message_id": topic_msg_id,
        "sms_status": sms_status,
        "sms_message_id": sms_msg_id,
    }
