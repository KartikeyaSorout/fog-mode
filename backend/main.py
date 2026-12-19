import base64
from datetime import datetime, timedelta, timezone
import os
import re
import secrets
from typing import Any, Dict, List, Optional, Tuple

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

try:
    import boto3
except Exception:  # pragma: no cover
    boto3 = None

app = FastAPI(title="Fog Mode API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class OtpRequest(BaseModel):
    phone: str


class EvaluateRequest(BaseModel):
    delay_minutes: int


class TripPayload(BaseModel):
    id: Optional[str] = None
    title: str
    train: Dict[str, Any]
    leg2: Dict[str, Any]


class WakeupCallRequest(BaseModel):
    trip_id: str
    phone: Optional[str] = None
    lang: str = "en"
    cutoff_iso: Optional[str] = None
    refundable_inr: int = 1160
    lead_minutes: int = 30
    trigger_connect: bool = False


SEED_TRIPS: List[Dict[str, Any]] = [
    {
        "id": "trip-12301",
        "title": "12301 (HWH → NDLS) → VOLVO-2330 (Chandigarh)",
        "train": {
            "train_no": "12301",
            "boarding_station": "HWH",
            "interchange_station": "NDLS",
            "scheduled_arrival_iso": "2026-12-18T10:05:00+05:30",
        },
        "leg2": {
            "service_id": "VOLVO-2330",
            "destination_city": "Chandigarh",
            "departure_iso": "2026-12-18T11:50:00+05:30",
            "fare_inr": 1160,
        },
    }
]

TRIPS_DB: Dict[str, Dict[str, Any]] = {t["id"]: t for t in SEED_TRIPS}
SHARE_TOKENS: Dict[str, Dict[str, Any]] = {}


def _parse_lines_to_trip(lines: List[str]) -> Dict[str, Any]:
    text = "\n".join(lines)

    train_match = re.search(r"\b(\d{5})\b", text)
    train_no = train_match.group(1) if train_match else "12301"

    route_match = re.search(
        r"\b([A-Z]{2,5})\s*(?:→|->|-|/|to)\s*([A-Z]{2,5})\b",
        text,
        flags=re.IGNORECASE,
    )
    from_station = route_match.group(1).upper() if route_match else "HWH"
    to_station = route_match.group(2).upper() if route_match else "NDLS"

    svc_match = re.search(r"\b((?:VOLVO|RSRTC|NUEGO|HRTC|BUS)[-\s]?\d{2,5})\b", text, re.I)
    service_id = svc_match.group(1).upper().replace(" ", "-") if svc_match else "VOLVO-2330"

    fare_match = re.search(r"(?:₹|rs\.?|inr)\s*([0-9]{2,5}(?:,[0-9]{3})?)", text, re.I)
    fare_inr = int(fare_match.group(1).replace(",", "")) if fare_match else 1160

    dest_city = "Chandigarh"
    for city in ("Chandigarh", "Jaipur", "Delhi", "New Delhi", "Dehradun", "Amritsar", "Agra", "Patna"):
        if re.search(rf"\b{re.escape(city)}\b", text, re.I):
            dest_city = city
            break

    return {
        "train": {
            "train_no": train_no,
            "boarding_station": from_station,
            "interchange_station": to_station,
            "scheduled_arrival_iso": "2026-12-18T10:05:00+05:30",
        },
        "leg2": {
            "service_id": service_id,
            "destination_city": dest_city,
            "departure_iso": "2026-12-18T11:50:00+05:30",
            "fare_inr": fare_inr,
        },
    }


def _extract_ticket_with_aws(image_bytes: bytes) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    region = os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION")
    if not region or not image_bytes or boto3 is None:
        return None, None
    try:
        textract = boto3.client("textract", region_name=region)
        resp = textract.detect_document_text(Document={"Bytes": image_bytes})
        lines = [
            b["Text"].strip()
            for b in resp.get("Blocks", [])
            if b.get("BlockType") == "LINE" and b.get("Text")
        ]
        if not lines:
            return None, None
        parsed = _parse_lines_to_trip(lines)
        parsed["raw_text"] = "\n".join(lines)[:1500]
        return parsed, "aws-textract"
    except Exception:
        return None, None


def _synthesize_polly_audio_b64(text: str, lang: str = "en") -> Optional[str]:
    region = os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION")
    if not region or boto3 is None:
        return None
    try:
        polly = boto3.client("polly", region_name=region)
        voice_id = "Kajal" if lang == "hi" else "Aditi"
        resp = polly.synthesize_speech(
            Text=text,
            OutputFormat="mp3",
            VoiceId=voice_id,
            Engine="standard",
        )
        stream = resp.get("AudioStream")
        if not stream:
            return None
        audio_bytes = stream.read()
        if not audio_bytes:
            return None
        return base64.b64encode(audio_bytes).decode("ascii")
    except Exception:
        return None


@app.get("/health")
def health():
    return {"ok": True, "service": "fog-mode-api"}


@app.post("/auth/send-otp")
def send_otp(payload: OtpRequest):
    digits = "".join(ch for ch in payload.phone if ch.isdigit())
    if len(digits) != 10:
        raise HTTPException(status_code=400, detail="Valid 10-digit phone required")
    return {"sent": True, "phone": digits, "otp": "123456"}


@app.get("/trips")
def list_trips():
    return {"trips": list(TRIPS_DB.values())}


@app.post("/trips")
def create_trip(payload: TripPayload):
    trip_id = payload.id or f"trip-{secrets.token_hex(3)}"
    trip = payload.model_dump()
    trip["id"] = trip_id
    TRIPS_DB[trip_id] = trip
    return {"trip": trip}


@app.post("/trips/{trip_id}/evaluate")
def evaluate_trip(trip_id: str, payload: EvaluateRequest):
    trip = TRIPS_DB.get(trip_id, SEED_TRIPS[0])
    sched = datetime.fromisoformat(trip["train"]["scheduled_arrival_iso"])
    dep_leg2 = datetime.fromisoformat(trip["leg2"]["departure_iso"])
    expected_arr = sched + timedelta(minutes=payload.delay_minutes)
    buffer_min = int((dep_leg2 - expected_arr).total_seconds() // 60)

    if buffer_min < 0:
        risk_level, risk_pct = "MISSED", 98
    elif buffer_min < 40:
        risk_level, risk_pct = "HIGH", 78
    elif buffer_min < 75:
        risk_level, risk_pct = "TIGHT", 35
    else:
        risk_level, risk_pct = "LOW", 10

    fare = int(trip["leg2"].get("fare_inr", 1160))
    cutoff = dep_leg2 - timedelta(minutes=30)

    return {
        "evaluation": {
            "expected_arrival_iso": expected_arr.isoformat(),
            "delay_minutes": payload.delay_minutes,
            "buffer_minutes": buffer_min,
            "risk_level": risk_level,
            "risk_pct": risk_pct,
            "refund_cutoff_iso": cutoff.isoformat(),
            "refundable_inr": fare,
        }
    }


@app.get("/trips/{trip_id}/backups")
def get_backups(trip_id: str):
    trip = TRIPS_DB.get(trip_id, SEED_TRIPS[0])
    dest = trip["leg2"].get("destination_city", "Chandigarh")
    return {
        "trip_id": trip_id,
        "backups": [
            {
                "id": "bk-1",
                "type": "bus",
                "operator": "RSRTC / NueGo AC Sleeper",
                "service": "VOLVO-2410",
                "departs": "2026-12-18T13:15:00+05:30",
                "arrives": "2026-12-18T18:10:00+05:30",
                "fare_inr": 980,
                "seats": 6,
                "tag": f"Best Buffer → {dest}",
            },
            {
                "id": "bk-2",
                "type": "train",
                "operator": "Indian Railways",
                "service": "12011 Kalka Shatabdi",
                "departs": "2026-12-18T14:00:00+05:30",
                "arrives": "2026-12-18T17:30:00+05:30",
                "fare_inr": 1120,
                "seats": 11,
                "tag": "Fastest",
            },
        ],
    }


@app.post("/tickets/parse")
async def parse_ticket(
    file: Optional[UploadFile] = File(default=None),
    ticket: Optional[UploadFile] = File(default=None),
    note: Optional[str] = Form(default=None),
):
    uploaded = file or ticket
    filename = uploaded.filename if uploaded else "ticket.png"
    raw_bytes = await uploaded.read() if uploaded else b""

    aws_parsed, engine = _extract_ticket_with_aws(raw_bytes)
    if aws_parsed:
        parsed = aws_parsed
    else:
        engine = "local-fallback"
        parsed = _parse_lines_to_trip([filename, note or ""])

    return {
        "source_file": filename,
        "engine": engine,
        "note": note,
        "parsed": parsed,
    }


@app.post("/trips/{trip_id}/share")
def create_share_link(trip_id: str):
    trip = TRIPS_DB.get(trip_id, SEED_TRIPS[0])
    token = secrets.token_urlsafe(8)
    expires_at = (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat()
    record = {
        "token": token,
        "trip_id": trip_id,
        "expires_at": expires_at,
        "public_summary": {
            "train_no": trip["train"]["train_no"],
            "route": f"{trip['train']['boarding_station']} → {trip['train']['interchange_station']}",
            "destination": trip["leg2"]["destination_city"],
        },
    }
    SHARE_TOKENS[token] = record
    return {"share_url": f"http://localhost:5173/s/{token}", **record}


@app.get("/share/{token}")
def get_share_link(token: str):
    record = SHARE_TOKENS.get(token)
    if not record:
        raise HTTPException(status_code=404, detail="Share link not found")
    expires_at = datetime.fromisoformat(record["expires_at"])
    if datetime.now(timezone.utc) > expires_at:
        raise HTTPException(status_code=410, detail="Share link expired")
    return record


@app.post("/alerts/wakeup-call")
def trigger_wakeup_call(payload: WakeupCallRequest):
    trip = TRIPS_DB.get(payload.trip_id, SEED_TRIPS[0])
    train_no = trip["train"]["train_no"]
    dest = trip["leg2"]["destination_city"]
    cutoff = payload.cutoff_iso or "refund cutoff"

    script = (
        f"फोग मोड अलर्ट: ट्रेन {train_no} से {dest} कनेक्शन के लिए रिफंड कटऑफ {cutoff} पर है। ₹{payload.refundable_inr} बचाने के लिए अभी जांचें।"
        if payload.lang == "hi"
        else f"Fog Mode alert: Train {train_no} to {dest} has a refund cutoff at {cutoff}. Check backup rides to protect ₹{payload.refundable_inr}."
    )

    audio_b64 = _synthesize_polly_audio_b64(script, payload.lang)
    engine = "amazon-polly" if audio_b64 else "local-fallback"

    connect_status = "skipped-demo"
    if (
        payload.trigger_connect
        and os.getenv("AWS_CONNECT_INSTANCE_ID")
        and os.getenv("AWS_CONNECT_CONTACT_FLOW_ID")
        and boto3 is not None
    ):
        try:
            connect = boto3.client(
                "connect",
                region_name=os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION"),
            )
            if payload.phone:
                connect.start_outbound_voice_contact(
                    DestinationPhoneNumber=f"+91{payload.phone}",
                    ContactFlowId=os.environ["AWS_CONNECT_CONTACT_FLOW_ID"],
                    InstanceId=os.environ["AWS_CONNECT_INSTANCE_ID"],
                )
                connect_status = "queued"
        except Exception:
            connect_status = "fallback-demo"

    return {
        "ok": True,
        "engine": engine,
        "connect_status": connect_status,
        "script": script,
        "audio_mp3_b64": audio_b64,
        "lead_minutes": payload.lead_minutes,
    }