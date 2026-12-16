from __future__ import annotations

import gzip
import math
import os
import shutil
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .north_india_data import IST

_LOCAL_DB_CACHE: sqlite3.Connection | None = None

# Major bus / ISBT hubs paired with Indian Railway stations (used alongside Haversine fallback)
CITY_BUS_HUBS: dict[str, list[dict[str, Any]]] = {
    "NDLS": [
        {"hub": "ISBT Kashmiri Gate", "city": "Delhi", "day_range": (18, 25), "night_range": (32, 52)},
        {"hub": "Majnu ka Tila", "city": "Delhi", "day_range": (25, 35), "night_range": (30, 48)},
        {"hub": "Dhaula Kuan", "city": "Delhi", "day_range": (20, 28), "night_range": (28, 44)},
        {"hub": "ISBT Anand Vihar", "city": "Delhi", "day_range": (34, 44), "night_range": (38, 58)},
    ],
    "DLI": [
        {"hub": "ISBT Kashmiri Gate", "city": "Delhi", "day_range": (10, 16), "night_range": (14, 24)},
        {"hub": "Majnu ka Tila", "city": "Delhi", "day_range": (18, 26), "night_range": (22, 36)},
    ],
    "ANVT": [
        {"hub": "ISBT Anand Vihar", "city": "Delhi", "day_range": (8, 13), "night_range": (10, 16)},
        {"hub": "ISBT Kashmiri Gate", "city": "Delhi", "day_range": (28, 38), "night_range": (35, 55)},
    ],
    "NZM": [
        {"hub": "ISBT Sarai Kale Khan", "city": "Delhi", "day_range": (10, 16), "night_range": (14, 24)},
        {"hub": "ISBT Kashmiri Gate", "city": "Delhi", "day_range": (32, 42), "night_range": (34, 52)},
    ],
    "JP": [
        {"hub": "Sindhi Camp ISBT", "city": "Jaipur", "day_range": (11, 18), "night_range": (16, 26)},
    ],
    "CNB": [
        {"hub": "Jhakarkati Bus Stand", "city": "Kanpur", "day_range": (15, 24), "night_range": (20, 32)},
    ],
    "LKO": [
        {"hub": "Alambagh Bus Stand", "city": "Lucknow", "day_range": (14, 22), "night_range": (18, 30)},
        {"hub": "Kaiserbagh Bus Stand", "city": "Lucknow", "day_range": (12, 20), "night_range": (16, 26)},
    ],
    "LJN": [
        {"hub": "Alambagh Bus Stand", "city": "Lucknow", "day_range": (12, 20), "night_range": (16, 28)},
    ],
    "CDG": [
        {"hub": "ISBT Sector 43 Chandigarh", "city": "Chandigarh", "day_range": (18, 28), "night_range": (22, 35)},
        {"hub": "ISBT Sector 17 Chandigarh", "city": "Chandigarh", "day_range": (15, 24), "night_range": (18, 30)},
    ],
    "DDN": [
        {"hub": "ISBT Dehradun", "city": "Dehradun", "day_range": (14, 22), "night_range": (18, 30)},
    ],
    "AGC": [
        {"hub": "Idgah Bus Stand Agra", "city": "Agra", "day_range": (10, 16), "night_range": (14, 22)},
        {"hub": "ISBT Agra", "city": "Agra", "day_range": (18, 28), "night_range": (22, 34)},
    ],
    "PRYJ": [
        {"hub": "Civil Lines Bus Stand", "city": "Prayagraj", "day_range": (10, 18), "night_range": (14, 24)},
    ],
    "BSB": [
        {"hub": "Varanasi Cantt Bus Stand", "city": "Varanasi", "day_range": (8, 14), "night_range": (12, 20)},
    ],
    "PNBE": [
        {"hub": "Patliputra ISBT Patna", "city": "Patna", "day_range": (22, 34), "night_range": (28, 44)},
    ],
    "UMB": [
        {"hub": "Ambala Cantt Bus Stand", "city": "Ambala", "day_range": (8, 14), "night_range": (12, 20)},
    ],
    "ASR": [
        {"hub": "ISBT Amritsar", "city": "Amritsar", "day_range": (12, 20), "night_range": (16, 26)},
    ],
    "ADI": [
        {"hub": "Gita Mandir Bus Stand", "city": "Ahmedabad", "day_range": (14, 22), "night_range": (18, 30)},
    ],
    "BPL": [
        {"hub": "ISBT Habibganj Bhopal", "city": "Bhopal", "day_range": (16, 25), "night_range": (20, 32)},
    ],
    "SBC": [
        {"hub": "Kempegowda (Majestic) Bus Stand", "city": "Bengaluru", "day_range": (8, 15), "night_range": (12, 22)},
    ],
    "SC": [
        {"hub": "Jubilee Bus Station (JBS)", "city": "Hyderabad", "day_range": (12, 20), "night_range": (16, 26)},
    ],
    "PUNE": [
        {"hub": "Shivajinagar Bus Stand", "city": "Pune", "day_range": (12, 20), "night_range": (16, 26)},
    ],
}


def get_db() -> sqlite3.Connection:
    global _LOCAL_DB_CACHE
    if _LOCAL_DB_CACHE is not None:
        return _LOCAL_DB_CACHE

    local_override = os.environ.get("LOCAL_RAIL_DB", "").strip()
    if local_override and Path(local_override).exists():
        conn = sqlite3.connect(f"file:{local_override}?mode=ro", uri=True, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        _LOCAL_DB_CACHE = conn
        return conn

    tmp_db = Path("/tmp/rail_catalog.db")
    if not tmp_db.exists():
        bucket = os.environ.get("CATALOG_BUCKET", "").strip()
        key = os.environ.get("CATALOG_KEY", "catalog/rail_catalog.db.gz").strip()
        if not bucket:
            raise RuntimeError("Rail catalog not configured (LOCAL_RAIL_DB or CATALOG_BUCKET required)")
        tmp_gz = Path("/tmp/rail_catalog.db.gz")
        import boto3

        s3 = boto3.client("s3")
        s3.download_file(bucket, key, str(tmp_gz))
        with gzip.open(tmp_gz, "rb") as f_in, open(tmp_db, "wb") as f_out:
            shutil.copyfileobj(f_in, f_out)
        tmp_gz.unlink(missing_ok=True)

    conn = sqlite3.connect(f"file:{tmp_db}?mode=ro", uri=True, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    _LOCAL_DB_CACHE = conn
    return conn


def haversine_km(lat1: float | None, lon1: float | None, lat2: float | None, lon2: float | None) -> float:
    if None in (lat1, lon1, lat2, lon2):
        return 0.0
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(a)), 1)


def get_station(code: str) -> dict[str, Any] | None:
    c = (code or "").strip().upper()
    if not c:
        return None
    row = get_db().execute("SELECT * FROM stations WHERE code = ?", (c,)).fetchone()
    return dict(row) if row else None


def search_stations(query: str, limit: int = 20) -> list[dict[str, Any]]:
    q = (query or "").strip()
    db = get_db()
    if not q:
        rows = db.execute(
            "SELECT * FROM stations WHERE code IN ('NDLS','ANVT','NZM','DLI','CNB','LKO','JP','PNBE','BSB','PRYJ','AGC','CDG','DDN','HWH','CSMT','SBC','SC','ADI','BPL','PUNE') ORDER BY name LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    qu = q.upper()
    like = f"%{q}%"
    rows = db.execute(
        """
        SELECT *,
               CASE
                 WHEN code = ? THEN 0
                 WHEN code LIKE ? THEN 1
                 WHEN UPPER(name) LIKE ? THEN 2
                 ELSE 3
               END AS rank
        FROM stations
        WHERE code LIKE ? OR name LIKE ? OR state LIKE ?
        ORDER BY rank, name
        LIMIT ?
        """,
        (qu, f"{qu}%", f"{qu}%", f"{qu}%", like, like, limit),
    ).fetchall()
    return [dict(r) for r in rows]


def search_trains(query: str, limit: int = 20) -> list[dict[str, Any]]:
    q = (query or "").strip()
    db = get_db()
    if not q:
        rows = db.execute(
            "SELECT * FROM trains WHERE number IN ('12301','12302','12951','12002','12417','12555','12393','12015','12423','22691','12627','12005','12309','12801') ORDER BY number LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    qu = q.upper()
    like = f"%{q}%"
    rows = db.execute(
        """
        SELECT *,
               CASE
                 WHEN number = ? THEN 0
                 WHEN number LIKE ? THEN 1
                 WHEN UPPER(name) LIKE ? THEN 2
                 ELSE 3
               END AS rank
        FROM trains
        WHERE number LIKE ? OR name LIKE ? OR from_name LIKE ? OR to_name LIKE ?
        ORDER BY rank, number
        LIMIT ?
        """,
        (qu, f"{qu}%", f"{qu}%", f"{qu}%", like, like, like, limit),
    ).fetchall()
    return [dict(r) for r in rows]


def get_train_with_stops(train_no: str) -> dict[str, Any] | None:
    tno = (train_no or "").strip()
    db = get_db()
    tr = db.execute("SELECT * FROM trains WHERE number = ?", (tno,)).fetchone()
    if not tr:
        return None
    stops = db.execute(
        """
        SELECT s.*, st.state, st.zone, st.lat, st.lon
        FROM stops s
        LEFT JOIN stations st ON st.code = s.station_code
        WHERE s.train_number = ?
        ORDER BY s.seq ASC
        """,
        (tno,),
    ).fetchall()
    return {
        "train": dict(tr),
        "stops": [dict(r) for r in stops],
    }


def get_bus_hubs_for_station(station_code: str) -> list[dict[str, Any]]:
    code = (station_code or "").strip().upper()
    if code in CITY_BUS_HUBS:
        return CITY_BUS_HUBS[code]
    st = get_station(code)
    city = st["name"] if st else code
    return [
        {"hub": f"{city} Main Bus Stand / ISBT", "city": city, "day_range": (14, 24), "night_range": (20, 34)}
    ]


def find_connecting_trains(
    from_station: str,
    to_station: str = "",
    limit: int = 20,
) -> list[dict[str, Any]]:
    fc = (from_station or "").strip().upper()
    tc = (to_station or "").strip().upper()
    if not fc:
        return []
    db = get_db()
    if tc and tc != fc:
        rows = db.execute(
            """
            SELECT t.number, t.name, t.train_type, t.from_code, t.to_code, t.to_name,
                   s1.station_code AS dep_station, s1.station_name AS dep_station_name,
                   COALESCE(s1.departure, s1.arrival) AS dep_time, s1.day AS dep_day,
                   s2.station_code AS arr_station, s2.station_name AS arr_station_name,
                   COALESCE(s2.arrival, s2.departure) AS arr_time, s2.day AS arr_day
            FROM stops s1
            JOIN stops s2 ON s1.train_number = s2.train_number AND s2.seq > s1.seq
            JOIN trains t ON t.number = s1.train_number
            WHERE s1.station_code = ? AND s2.station_code = ?
            ORDER BY dep_time ASC
            LIMIT ?
            """,
            (fc, tc, limit),
        ).fetchall()
    else:
        rows = db.execute(
            """
            SELECT t.number, t.name, t.train_type, t.from_code, t.to_code, t.to_name,
                   s1.station_code AS dep_station, s1.station_name AS dep_station_name,
                   COALESCE(s1.departure, s1.arrival) AS dep_time, s1.day AS dep_day,
                   t.to_code AS arr_station, t.to_name AS arr_station_name,
                   t.arrival AS arr_time, 1 AS arr_day
            FROM stops s1
            JOIN trains t ON t.number = s1.train_number
            WHERE s1.station_code = ? AND s1.departure IS NOT NULL
            ORDER BY dep_time ASC
            LIMIT ?
            """,
            (fc, limit),
        ).fetchall()
    return [dict(r) for r in rows]


def _hhmmss_to_dt(anchor_date: datetime, hhmmss: str | None, day_offset: int = 0) -> datetime:
    if not hhmmss or hhmmss == "None":
        return anchor_date
    parts = [int(p) for p in hhmmss.split(":")[:3]]
    h, m = parts[0], parts[1]
    s = parts[2] if len(parts) > 2 else 0
    return anchor_date.replace(hour=h, minute=m, second=s, microsecond=0) + timedelta(days=day_offset)


def infer_priority_tier(train_type: str, train_name: str) -> str:
    txt = f"{train_type} {train_name}".upper()
    for kw in ("RAJDHANI", "SHATABDI", "VANDE", "DURONTO", "TEJAS", "GATIMAAN", "RAJ", "SHTB"):
        if kw in txt:
            return "PREMIUM"
    return "EXPRESS"


def build_train_telemetry_from_catalog(
    train_no: str,
    boarding_station: str,
    interchange_station: str,
    now_ist: datetime,
    reported_delay_min: int = 0,
    staleness_min: int = 0,
    boarded: bool = True,
    assigned_platform: int | None = None,
) -> dict[str, Any] | None:
    """
    Construct a rich, schedule-accurate TrainTelemetry dict from the real Indian Railways
    5,208-train / 417,080-stop catalog, anchored cleanly to `now_ist` so connections
    and wall-clock dead-reckoning work realistically for any real train & stop pair.
    """
    info = get_train_with_stops(train_no)
    if not info:
        return None
    tr = info["train"]
    stops = info["stops"]
    if not stops:
        return None

    b_code = (boarding_station or stops[0]["station_code"]).strip().upper()
    i_code = (interchange_station or stops[-1]["station_code"]).strip().upper()

    b_idx = next((idx for idx, s in enumerate(stops) if s["station_code"] == b_code), 0)
    i_idx = next((idx for idx, s in enumerate(stops) if s["station_code"] == i_code and idx > b_idx), len(stops) - 1)
    if i_idx <= b_idx:
        b_idx = 0
        i_idx = len(stops) - 1

    b_stop = stops[b_idx]
    i_stop = stops[i_idx]
    prev_stop = stops[max(b_idx, i_idx - 2)]
    next_stop = stops[max(b_idx + 1, i_idx - 1)]

    # Anchor scheduled arrival at interchange in the upcoming 1..8h window preserving real timetable hour:min
    raw_arr = i_stop["arrival"] or i_stop["departure"] or tr["arrival"] or "22:00:00"
    sched_arr = _hhmmss_to_dt(now_ist, raw_arr, 0)
    if sched_arr <= now_ist - timedelta(minutes=30):
        sched_arr += timedelta(days=1)

    # Calculate true timetable duration from boarding & previous stop to interchange
    b_day = int(b_stop.get("day") or 1)
    i_day = int(i_stop.get("day") or 1)
    n_day = int(next_stop.get("day") or 1)

    b_sched_raw = b_stop["departure"] or b_stop["arrival"] or tr["departure"] or "08:00:00"
    n_sched_raw = next_stop["arrival"] or next_stop["departure"] or raw_arr

    # Compute exact minute delta between stops using (day, HH:MM:SS)
    base_day = now_ist.replace(hour=0, minute=0, second=0, microsecond=0)
    abs_i = _hhmmss_to_dt(base_day, raw_arr, i_day - 1)
    abs_b = _hhmmss_to_dt(base_day, b_sched_raw, b_day - 1)
    abs_n = _hhmmss_to_dt(base_day, n_sched_raw, n_day - 1)

    dur_b_to_i = max(30, int((abs_i - abs_b).total_seconds() // 60))
    dur_n_to_i = max(15, min(dur_b_to_i - 5, int((abs_i - abs_n).total_seconds() // 60)))

    boarding_sched = sched_arr - timedelta(minutes=dur_b_to_i)
    next_station_sched = sched_arr - timedelta(minutes=dur_n_to_i)

    # Haversine distance from next_stop -> interchange_stop
    dist_km = int(
        round(
            haversine_km(
                next_stop.get("lat"),
                next_stop.get("lon"),
                i_stop.get("lat"),
                i_stop.get("lon"),
            )
            or max(25, tr.get("distance", 200) // max(2, i_idx - b_idx))
        )
    )

    priority = infer_priority_tier(tr.get("train_type", ""), tr.get("name", ""))
    slack_min = 35 if priority == "PREMIUM" else 42
    if dist_km < 60:
        slack_min = 18

    return {
        "train_no": tr["number"],
        "train_name": tr["name"],
        "run_date": now_ist.strftime("%Y-%m-%d"),
        "corridor_segment": f"{prev_stop['station_code']}-{i_stop['station_code']}",
        "priority_tier": priority,
        "origin_station": stops[0]["station_code"],
        "interchange_station": i_stop["station_code"],
        "boarding_station": b_stop["station_code"],
        "boarding_sched_iso": boarding_sched.isoformat(),
        "scheduled_arrival_iso": sched_arr.isoformat(),
        "last_station_code": prev_stop["station_code"],
        "next_station_code": next_stop["station_code"],
        "next_station_sched_iso": next_station_sched.isoformat(),
        "reported_delay_min": int(reported_delay_min),
        "last_api_update_iso": (now_ist - timedelta(minutes=int(staleness_min))).isoformat(),
        "remaining_distance_km": max(15, dist_km),
        "remaining_slack_min": slack_min,
        "assigned_platform": assigned_platform,
        "boarded": bool(boarded),
    }


def compute_dynamic_interstation_minutes(
    from_code: str,
    to_hub_or_code: str,
    clock_ist: datetime,
) -> tuple[int, int, str]:
    """
    Compute realistic station-to-station or station-to-bus-hub transfer time across ALL
    8,990 Indian stations using known ISBT matrices first, then Haversine coordinate distance.
    """
    fc = (from_code or "").strip().upper()
    tc = (to_hub_or_code or "").strip()
    clock_min = clock_ist.hour * 60 + clock_ist.minute
    is_night = clock_min >= 23 * 60 + 10 or clock_min < 5 * 60 + 30

    for hub in CITY_BUS_HUBS.get(fc, []):
        if hub["hub"].lower() == tc.lower():
            rng = hub["night_range"] if is_night else hub["day_range"]
            label = (
                f"Night Fog Auto/Cab to {hub['hub']}"
                if is_night
                else f"Metro / City Transit to {hub['hub']}"
            )
            return rng[0], rng[1], label

    st1 = get_station(fc)
    st2 = get_station(tc.upper())
    if st1 and st2:
        km = haversine_km(st1.get("lat"), st1.get("lon"), st2.get("lat"), st2.get("lon"))
        if km <= 1.5:
            return (10, 18, f"Walk / Foot-Bridge to {st2['name']}")
        speed_kmh = 18.0 if is_night else 26.0
        base = max(14, int(round((km / speed_kmh) * 60)) + 8)
        label = (
            f"Night Fog Cab (~{km} km) to {st2['name']}"
            if is_night
            else f"City Metro/Cab (~{km} km) to {st2['name']}"
        )
        return base, int(round(base * 1.45)), label

    return ((26, 44, f"Night Cab/Auto to {tc}") if is_night else (18, 30, f"City Transit to {tc}"))
