from __future__ import annotations

import gzip
import math
import os
import shutil
import sqlite3
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .north_india_data import IST, STATION_META
from .starter_catalog import STARTER_STATIONS, STARTER_STOPS, STARTER_TRAINS

_LOCAL_DB_CACHE: sqlite3.Connection | None = None
_LOCAL_DB_SOURCE: str | None = None
_CATALOG_MODE: str = "starter_pack"

# Bidirectional Indian Railways station code aliases (modern IRCTC <-> DataMeet legacy)
STATION_ALIASES: dict[str, str] = {
    "PRYJ": "ALD",
    "ALD": "PRYJ",
    "DDU": "MGS",
    "MGS": "DDU",
    "MMCT": "BCT",
    "BCT": "MMCT",
    "RKMP": "HBJ",
    "HBJ": "RKMP",
    "BSBS": "MUV",
    "MUV": "BSBS",
    "AYC": "FD",
    "FD": "AYC",
    "VGLJ": "JHS",
    "JHS": "VGLJ",
    "CSMT": "CSTM",
    "CSTM": "CSMT",
}

NAME_SYNONYMS: dict[str, list[str]] = {
    "PRAYAGRAJ": ["ALLAHABAD", "PRYJ", "ALD"],
    "PRYJ": ["ALLAHABAD", "ALD"],
    "UPADHYAYA": ["MUGHAL SARAI", "MGS", "DDU"],
    "DDU": ["MUGHAL SARAI", "MGS"],
    "DEEN DAYAL": ["MUGHAL SARAI", "MGS"],
    "KAMALAPATI": ["HABIBGANJ", "HBJ", "RKMP"],
    "RKMP": ["HABIBGANJ", "HBJ"],
    "MUMBAI CENTRAL": ["BCT", "MMCT"],
    "MMCT": ["BCT", "MUMBAI CENTRAL"],
    "BANARAS": ["MANDUADIH", "MUV", "BSBS"],
    "BSBS": ["MANDUADIH", "MUV"],
    "AYODHYA": ["FAIZABAD", "FD", "AY", "AYC"],
    "AYC": ["FAIZABAD", "FD", "AYODHYA"],
    "VIRANGANA": ["JHANSI", "JHS", "VGLJ"],
    "VGLJ": ["JHANSI", "JHS"],
    "CSMT": ["CSTM", "MUMBAI CST"],
}

INTERCHANGE_HUB_GROUPS: dict[str, list[str]] = {
    "NDLS": ["NDLS", "NZM", "DLI", "ANVT", "DEC", "DEE"],
    "DLI": ["DLI", "NDLS", "NZM", "ANVT", "DEE"],
    "DEE": ["DEE", "NDLS", "DLI", "DEC", "NZM"],
    "DEC": ["DEC", "NDLS", "DEE", "DLI"],
    "NZM": ["NZM", "NDLS", "ANVT", "DLI"],
    "ANVT": ["ANVT", "NDLS", "NZM", "GZB"],
    "LKO": ["LKO", "LJN"],
    "LJN": ["LJN", "LKO"],
    "PNBE": ["PNBE", "RJPB"],
    "RJPB": ["RJPB", "PNBE"],
    "CSMT": ["CSMT", "CSTM", "MMCT", "BCT", "BDTS"],
    "CSTM": ["CSTM", "CSMT", "BCT", "MMCT", "BDTS"],
    "MMCT": ["MMCT", "BCT", "BDTS", "CSTM", "CSMT"],
    "BCT": ["BCT", "MMCT", "BDTS", "CSTM", "CSMT"],
    "BDTS": ["BDTS", "BCT", "MMCT", "BVI", "CSTM"],
}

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
    "DEE": [
        {"hub": "ISBT Kashmiri Gate", "city": "Delhi", "day_range": (16, 24), "night_range": (22, 36)},
        {"hub": "Dhaula Kuan", "city": "Delhi", "day_range": (22, 32), "night_range": (26, 40)},
    ],
    "DEC": [
        {"hub": "Dhaula Kuan", "city": "Delhi", "day_range": (10, 16), "night_range": (14, 24)},
        {"hub": "ISBT Kashmiri Gate", "city": "Delhi", "day_range": (28, 38), "night_range": (34, 52)},
    ],
    "ANVT": [
        {"hub": "ISBT Anand Vihar", "city": "Delhi", "day_range": (8, 13), "night_range": (10, 16)},
        {"hub": "ISBT Kashmiri Gate", "city": "Delhi", "day_range": (28, 38), "night_range": (35, 55)},
    ],
    "NZM": [
        {"hub": "ISBT Sarai Kale Khan", "city": "Delhi", "day_range": (10, 16), "night_range": (14, 24)},
        {"hub": "ISBT Kashmiri Gate", "city": "Delhi", "day_range": (32, 42), "night_range": (34, 52)},
    ],
    "JP": [{"hub": "Sindhi Camp ISBT", "city": "Jaipur", "day_range": (11, 18), "night_range": (16, 26)}],
    "CNB": [{"hub": "Jhakarkati Bus Stand", "city": "Kanpur", "day_range": (15, 24), "night_range": (20, 32)}],
    "LKO": [
        {"hub": "Alambagh Bus Stand", "city": "Lucknow", "day_range": (14, 22), "night_range": (18, 30)},
        {"hub": "Kaiserbagh Bus Stand", "city": "Lucknow", "day_range": (12, 20), "night_range": (16, 26)},
    ],
    "LJN": [{"hub": "Alambagh Bus Stand", "city": "Lucknow", "day_range": (12, 20), "night_range": (16, 28)}],
    "CDG": [
        {"hub": "ISBT Sector 43 Chandigarh", "city": "Chandigarh", "day_range": (18, 28), "night_range": (22, 35)},
        {"hub": "ISBT Sector 17 Chandigarh", "city": "Chandigarh", "day_range": (15, 24), "night_range": (18, 30)},
    ],
    "DDN": [{"hub": "ISBT Dehradun", "city": "Dehradun", "day_range": (14, 22), "night_range": (18, 30)}],
    "AGC": [
        {"hub": "Idgah Bus Stand Agra", "city": "Agra", "day_range": (10, 16), "night_range": (14, 22)},
        {"hub": "ISBT Agra", "city": "Agra", "day_range": (18, 28), "night_range": (22, 34)},
    ],
    "PRYJ": [{"hub": "Civil Lines Bus Stand", "city": "Prayagraj", "day_range": (10, 18), "night_range": (14, 24)}],
    "ALD": [{"hub": "Civil Lines Bus Stand", "city": "Prayagraj", "day_range": (10, 18), "night_range": (14, 24)}],
    "BSB": [{"hub": "Varanasi Cantt Bus Stand", "city": "Varanasi", "day_range": (8, 14), "night_range": (12, 20)}],
    "PNBE": [{"hub": "Patliputra ISBT Patna", "city": "Patna", "day_range": (22, 34), "night_range": (28, 44)}],
    "UMB": [{"hub": "Ambala Cantt Bus Stand", "city": "Ambala", "day_range": (8, 14), "night_range": (12, 20)}],
    "ASR": [{"hub": "ISBT Amritsar", "city": "Amritsar", "day_range": (12, 20), "night_range": (16, 26)}],
    "ADI": [{"hub": "Gita Mandir Bus Stand", "city": "Ahmedabad", "day_range": (14, 22), "night_range": (18, 30)}],
    "BPL": [{"hub": "ISBT Habibganj Bhopal", "city": "Bhopal", "day_range": (16, 25), "night_range": (20, 32)}],
    "HBJ": [{"hub": "ISBT Habibganj Bhopal", "city": "Bhopal", "day_range": (8, 14), "night_range": (12, 20)}],
    "RKMP": [{"hub": "ISBT Habibganj Bhopal", "city": "Bhopal", "day_range": (8, 14), "night_range": (12, 20)}],
    "BDTS": [
        {"hub": "Borivali / Western Express Bus Hub", "city": "Mumbai", "day_range": (18, 30), "night_range": (22, 36)},
        {"hub": "Dadar TT MSRTC Stand", "city": "Mumbai", "day_range": (16, 26), "night_range": (20, 32)},
    ],
    "BCT": [{"hub": "Mumbai Central MSRTC Stand", "city": "Mumbai", "day_range": (6, 12), "night_range": (10, 16)}],
    "MMCT": [{"hub": "Mumbai Central MSRTC Stand", "city": "Mumbai", "day_range": (6, 12), "night_range": (10, 16)}],
    "SBC": [{"hub": "Kempegowda (Majestic) Bus Stand", "city": "Bengaluru", "day_range": (8, 15), "night_range": (12, 22)}],
    "SC": [{"hub": "Jubilee Bus Station (JBS)", "city": "Hyderabad", "day_range": (12, 20), "night_range": (16, 26)}],
    "PUNE": [{"hub": "Shivajinagar Bus Stand", "city": "Pune", "day_range": (12, 20), "night_range": (16, 26)}],
}

_STARTER_STATIONS_MAP: dict[str, dict[str, Any]] = {
    s[0]: {"code": s[0], "name": s[1], "state": s[2], "zone": s[3], "lat": s[4], "lon": s[5]}
    for s in STARTER_STATIONS
}

_STARTER_TRAINS_MAP: dict[str, dict[str, Any]] = {
    t[0]: {
        "number": t[0],
        "name": t[1],
        "train_type": t[2],
        "zone": t[3],
        "from_code": t[4],
        "from_name": t[5],
        "to_code": t[6],
        "to_name": t[7],
        "departure": t[8],
        "arrival": t[9],
        "distance": t[10],
        "duration_min": t[11],
    }
    for t in STARTER_TRAINS
}

_STARTER_STOPS_BY_TRAIN: dict[str, list[dict[str, Any]]] = {}
for _st in STARTER_STOPS:
    _st_meta = _STARTER_STATIONS_MAP.get(_st[2], {})
    _STARTER_STOPS_BY_TRAIN.setdefault(_st[0], []).append(
        {
            "train_number": _st[0],
            "seq": _st[1],
            "station_code": _st[2],
            "station_name": _st[3],
            "arrival": _st[4],
            "departure": _st[5],
            "day": _st[6],
            "state": _st_meta.get("state", ""),
            "zone": _st_meta.get("zone", ""),
            "lat": _st_meta.get("lat"),
            "lon": _st_meta.get("lon"),
        }
    )


def expand_station_codes(code: str) -> list[str]:
    c = (code or "").strip().upper()
    if not c:
        return []
    alias = STATION_ALIASES.get(c)
    return [c, alias] if alias else [c]


def _build_starter_db(db_path: Path) -> None:
    tmp_path = db_path.with_suffix(".tmp")
    if tmp_path.exists():
        tmp_path.unlink()
    conn = sqlite3.connect(tmp_path)
    cur = conn.cursor()
    cur.executescript(
        """
        CREATE TABLE stations (code TEXT PRIMARY KEY, name TEXT NOT NULL, state TEXT, zone TEXT, lat REAL, lon REAL);
        CREATE TABLE trains (number TEXT PRIMARY KEY, name TEXT NOT NULL, train_type TEXT, zone TEXT, from_code TEXT, from_name TEXT, to_code TEXT, to_name TEXT, departure TEXT, arrival TEXT, distance INTEGER, duration_min INTEGER);
        CREATE TABLE stops (train_number TEXT NOT NULL, seq INTEGER NOT NULL, station_code TEXT NOT NULL, station_name TEXT NOT NULL, arrival TEXT, departure TEXT, day INTEGER, PRIMARY KEY (train_number, seq));
        CREATE INDEX idx_stations_name ON stations(name);
        CREATE INDEX idx_trains_name ON trains(name);
        CREATE INDEX idx_trains_from_to ON trains(from_code, to_code);
        CREATE INDEX idx_stops_station ON stops(station_code, train_number);
        """
    )
    cur.executemany("INSERT INTO stations VALUES (?, ?, ?, ?, ?, ?)", STARTER_STATIONS)
    cur.executemany("INSERT INTO trains VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", STARTER_TRAINS)
    cur.executemany("INSERT INTO stops VALUES (?, ?, ?, ?, ?, ?, ?)", STARTER_STOPS)
    conn.commit()
    conn.close()
    tmp_path.replace(db_path)


def _open_ro(path: Path, mode_label: str) -> sqlite3.Connection:
    global _LOCAL_DB_CACHE, _LOCAL_DB_SOURCE, _CATALOG_MODE
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    _LOCAL_DB_CACHE = conn
    _LOCAL_DB_SOURCE = str(path)
    _CATALOG_MODE = mode_label
    return conn


def get_db() -> sqlite3.Connection:
    global _LOCAL_DB_CACHE, _LOCAL_DB_SOURCE
    local_override = os.environ.get("LOCAL_RAIL_DB", "").strip()
    if local_override and Path(local_override).exists():
        if _LOCAL_DB_CACHE is not None and _LOCAL_DB_SOURCE == local_override:
            return _LOCAL_DB_CACHE
        return _open_ro(Path(local_override), "full_datameet")

    if _LOCAL_DB_CACHE is not None:
        return _LOCAL_DB_CACHE

    repo_db = Path(__file__).resolve().parents[3] / "data" / "rail_compiled" / "rail_catalog.db"
    if repo_db.exists():
        return _open_ro(repo_db, "full_datameet")

    tmp_dir = Path(tempfile.gettempdir())
    tmp_db = tmp_dir / "rail_catalog.db"
    if tmp_db.exists():
        return _open_ro(tmp_db, "full_datameet")

    bucket = os.environ.get("CATALOG_BUCKET", "").strip()
    key = os.environ.get("CATALOG_KEY", "catalog/rail_catalog.db.gz").strip()
    if bucket:
        tmp_gz = tmp_dir / "rail_catalog.db.gz"
        try:
            import boto3

            boto3.client("s3").download_file(bucket, key, str(tmp_gz))
            with gzip.open(tmp_gz, "rb") as f_in, open(tmp_db, "wb") as f_out:
                shutil.copyfileobj(f_in, f_out)
            tmp_gz.unlink(missing_ok=True)
            return _open_ro(tmp_db, "full_datameet")
        except Exception:
            tmp_gz.unlink(missing_ok=True)
            tmp_db.unlink(missing_ok=True)

    starter_db = tmp_dir / "fog_starter_catalog_v2.db"
    if not starter_db.exists():
        _build_starter_db(starter_db)
    return _open_ro(starter_db, "starter_pack")


def get_catalog_stats() -> dict[str, Any]:
    db = get_db()
    st_cnt = db.execute("SELECT COUNT(*) FROM stations").fetchone()[0]
    tr_cnt = db.execute("SELECT COUNT(*) FROM trains").fetchone()[0]
    sp_cnt = db.execute("SELECT COUNT(*) FROM stops").fetchone()[0]
    return {
        "stations": int(st_cnt),
        "trains": int(tr_cnt),
        "stops": int(sp_cnt),
        "source": _CATALOG_MODE,
    }


def infer_station_profile(station_code: str) -> dict[str, Any]:
    """Infer platform count and FOB transfer ranges for ANY station using curated overrides + stop density."""
    code = (station_code or "").strip().upper()
    for cand in expand_station_codes(code):
        if cand in STATION_META:
            return STATION_META[cand]
    db = get_db()
    st = get_station(code)
    codes = expand_station_codes(code)
    placeholders = ",".join("?" for _ in codes) or "?"
    row = db.execute(
        f"SELECT COUNT(*) AS cnt FROM stops WHERE station_code IN ({placeholders}) AND (arrival IS NULL OR departure IS NULL OR arrival != departure)",
        tuple(codes or [code]),
    ).fetchone()
    stop_cnt = int(row["cnt"]) if row else 0
    is_full = _CATALOG_MODE == "full_datameet"
    mega_thresh, major_thresh, std_thresh = (120, 40, 12) if is_full else (5, 3, 2)
    name = f"{st['name']} ({code})" if st else code
    if stop_cnt >= mega_thresh:
        return {"name": name, "platforms": 16, "same_pf_walk_min": 6, "cross_fob_walk_min": 20, "unknown_pf_range": (8, 22)}
    if stop_cnt >= major_thresh:
        return {"name": name, "platforms": 8, "same_pf_walk_min": 5, "cross_fob_walk_min": 15, "unknown_pf_range": (6, 17)}
    if stop_cnt >= std_thresh:
        return {"name": name, "platforms": 4, "same_pf_walk_min": 4, "cross_fob_walk_min": 11, "unknown_pf_range": (5, 12)}
    return {"name": name, "platforms": 2, "same_pf_walk_min": 3, "cross_fob_walk_min": 8, "unknown_pf_range": (4, 9)}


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
    db = get_db()
    for cand in expand_station_codes(c):
        row = db.execute("SELECT * FROM stations WHERE code = ?", (cand,)).fetchone()
        if row:
            return dict(row)
    for cand in expand_station_codes(c):
        if cand in _STARTER_STATIONS_MAP:
            return dict(_STARTER_STATIONS_MAP[cand])
    return None


def search_stations(query: str, limit: int = 20) -> list[dict[str, Any]]:
    q = (query or "").strip()
    db = get_db()
    if not q:
        rows = db.execute(
            "SELECT * FROM stations WHERE code IN ('NDLS','ANVT','NZM','DLI','DEE','CNB','LKO','JP','PNBE','BSB','ALD','PRYJ','AGC','CDG','DDN','HWH','CSTM','CSMT','BCT','MMCT','BDTS','SBC','SC','ADI','BPL','HBJ','PUNE') ORDER BY name LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    qu = q.upper()
    terms = [q]
    for key, extra in NAME_SYNONYMS.items():
        if key in qu or qu in key:
            terms.extend(extra)
    seen: set[str] = set()
    results: list[dict[str, Any]] = []

    for term in terms[:5]:
        tu = term.upper()
        like = f"%{term}%"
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
            (tu, f"{tu}%", f"{tu}%", f"{tu}%", like, like, limit),
        ).fetchall()
        for r in rows:
            d = dict(r)
            if d["code"] not in seen:
                seen.add(d["code"])
                results.append(d)
                if len(results) >= limit:
                    break
        if len(results) >= limit:
            break

    # Supplement modern station codes from starter overlay (e.g. PRYJ, DDU, MMCT, RKMP, CSMT)
    for code, st in _STARTER_STATIONS_MAP.items():
        if code in seen:
            continue
        if qu in code or q.lower() in st["name"].lower() or q.lower() in st.get("state", "").lower():
            seen.add(code)
            results.append(dict(st))
            if len(results) >= limit:
                break

    return results[:limit]


def search_trains(query: str, limit: int = 20) -> list[dict[str, Any]]:
    q = (query or "").strip()
    db = get_db()
    if not q:
        rows = db.execute(
            "SELECT * FROM trains WHERE number IN ('12301','12302','12215','12951','12002','12417','12555','12393','12015','12423','22691','12627','12005','12309','12801') ORDER BY number LIMIT ?",
            (limit,),
        ).fetchall()
        out = [dict(r) for r in rows]
        seen = {t["number"] for t in out}
        for num in ("22436", "22435", "20171", "12215"):
            if num not in seen and num in _STARTER_TRAINS_MAP and len(out) < limit:
                out.append(dict(_STARTER_TRAINS_MAP[num]))
                seen.add(num)
        return out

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
    out = [dict(r) for r in rows]
    seen = {t["number"] for t in out}

    # Merge supplemental modern trains (Vande Bharat / Amrit Bharat / Garib Rath) not in SQLite
    ql = q.lower()
    for num, tr in _STARTER_TRAINS_MAP.items():
        if num in seen:
            continue
        if (
            num.startswith(qu)
            or qu in num
            or ql in tr["name"].lower()
            or ql in tr["from_name"].lower()
            or ql in tr["to_name"].lower()
            or qu == tr["from_code"]
            or qu == tr["to_code"]
        ):
            out.append(dict(tr))
            seen.add(num)
            if len(out) >= limit:
                break
    return out[:limit]


def _commercial_halts(stops: list[dict[str, Any]], keep_codes: set[str] | None = None) -> list[dict[str, Any]]:
    """Filter out non-stopping DataMeet passing waypoints (where arrival == departure)."""
    if len(stops) <= 2:
        return stops
    keep = keep_codes or set()
    halts = [
        s
        for idx, s in enumerate(stops)
        if idx == 0
        or idx == len(stops) - 1
        or s.get("arrival") != s.get("departure")
        or s.get("station_code") in keep
    ]
    return halts if len(halts) >= 2 else stops


def get_train_with_stops(train_no: str, include_passing: bool = False) -> dict[str, Any] | None:
    tno = (train_no or "").strip()
    if not tno:
        return None
    db = get_db()
    tr = db.execute("SELECT * FROM trains WHERE number = ?", (tno,)).fetchone()
    if tr:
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
        raw_stops = [dict(r) for r in stops]
        usable = raw_stops if include_passing else _commercial_halts(raw_stops)
        return {
            "train": dict(tr),
            "stops": usable,
            "all_stops_count": len(raw_stops),
        }

    if tno in _STARTER_TRAINS_MAP:
        st_list = [dict(s) for s in _STARTER_STOPS_BY_TRAIN.get(tno, [])]
        return {
            "train": dict(_STARTER_TRAINS_MAP[tno]),
            "stops": st_list,
            "all_stops_count": len(st_list),
        }
    return None


def get_bus_hubs_for_station(station_code: str) -> list[dict[str, Any]]:
    code = (station_code or "").strip().upper()
    for cand in expand_station_codes(code):
        if cand in CITY_BUS_HUBS:
            return CITY_BUS_HUBS[cand]
    st = get_station(code)
    city = st["name"] if st else code
    return [
        {"hub": f"{city} Main Bus Stand / ISBT", "city": city, "day_range": (14, 24), "night_range": (20, 34)}
    ]


def find_connecting_trains(
    from_station: str,
    to_station: str = "",
    limit: int = 20,
    after_hhmm: str = "",
) -> list[dict[str, Any]]:
    fc_list = expand_station_codes(from_station)
    tc_list = expand_station_codes(to_station) if to_station else []
    if not fc_list:
        return []
    db = get_db()
    f_ph = ",".join("?" for _ in fc_list)
    order_clause = (
        "ORDER BY CASE WHEN COALESCE(s1.departure, s1.arrival) >= ? THEN 0 ELSE 1 END, dep_time ASC"
        if after_hhmm
        else "ORDER BY dep_time ASC"
    )
    order_params = (after_hhmm,) if after_hhmm else ()

    if tc_list and not set(tc_list).intersection(fc_list):
        t_ph = ",".join("?" for _ in tc_list)
        sql = f"""
            SELECT t.number, t.name, t.train_type, t.from_code, t.to_code, t.to_name,
                   s1.station_code AS dep_station, s1.station_name AS dep_station_name,
                   COALESCE(s1.departure, s1.arrival) AS dep_time, s1.day AS dep_day,
                   s2.station_code AS arr_station, s2.station_name AS arr_station_name,
                   COALESCE(s2.arrival, s2.departure) AS arr_time, s2.day AS arr_day
            FROM stops s1
            JOIN stops s2 ON s1.train_number = s2.train_number AND s2.seq > s1.seq
            JOIN trains t ON t.number = s1.train_number
            WHERE s1.station_code IN ({f_ph})
              AND s2.station_code IN ({t_ph})
              AND (s1.arrival IS NULL OR s1.departure IS NULL OR s1.arrival != s1.departure)
              AND (s2.arrival IS NULL OR s2.departure IS NULL OR s2.arrival != s2.departure)
            {order_clause}
            LIMIT ?
        """
        rows = db.execute(sql, tuple(fc_list + tc_list) + order_params + (limit,)).fetchall()
    else:
        sql = f"""
            SELECT t.number, t.name, t.train_type, t.from_code, t.to_code, t.to_name,
                   s1.station_code AS dep_station, s1.station_name AS dep_station_name,
                   COALESCE(s1.departure, s1.arrival) AS dep_time, s1.day AS dep_day,
                   t.to_code AS arr_station, t.to_name AS arr_station_name,
                   t.arrival AS arr_time, 1 AS arr_day
            FROM stops s1
            JOIN trains t ON t.number = s1.train_number
            WHERE s1.station_code IN ({f_ph})
              AND s1.departure IS NOT NULL
              AND (s1.arrival IS NULL OR s1.arrival != s1.departure)
            {order_clause}
            LIMIT ?
        """
        rows = db.execute(sql, tuple(fc_list) + order_params + (limit,)).fetchall()

    out = [dict(r) for r in rows]
    seen = {r["number"] for r in out}

    # Include modern Vande Bharat / Amrit Bharat overlay matches not in SQLite
    fc_set = set(fc_list)
    tc_set = set(tc_list)
    for num, st_list in _STARTER_STOPS_BY_TRAIN.items():
        if num in seen or len(out) >= limit:
            continue
        tr = _STARTER_TRAINS_MAP[num]
        s1_idx = next((i for i, s in enumerate(st_list) if s["station_code"] in fc_set and s.get("departure")), None)
        if s1_idx is None:
            continue
        s1 = st_list[s1_idx]
        if tc_set and not tc_set.intersection(fc_set):
            s2 = next((s for s in st_list[s1_idx + 1 :] if s["station_code"] in tc_set), None)
            if not s2:
                continue
        else:
            s2 = st_list[-1]
        out.append(
            {
                "number": num,
                "name": tr["name"],
                "train_type": tr["train_type"],
                "from_code": tr["from_code"],
                "to_code": tr["to_code"],
                "to_name": tr["to_name"],
                "dep_station": s1["station_code"],
                "dep_station_name": s1["station_name"],
                "dep_time": s1.get("departure") or s1.get("arrival"),
                "dep_day": s1.get("day", 1),
                "arr_station": s2["station_code"],
                "arr_station_name": s2["station_name"],
                "arr_time": s2.get("arrival") or s2.get("departure"),
                "arr_day": s2.get("day", 1),
            }
        )
        seen.add(num)

    if after_hhmm:
        out.sort(key=lambda r: (0 if (r.get("dep_time") or "") >= after_hhmm else 1, r.get("dep_time") or ""))
    return out[:limit]


def _hhmmss_to_dt(anchor_date: datetime, hhmmss: str | None, day_offset: int = 0) -> datetime:
    if not hhmmss or hhmmss == "None":
        return anchor_date + timedelta(days=day_offset)
    try:
        parts = [int(p) for p in str(hhmmss).strip().split(":")[:3]]
        h, m = parts[0], parts[1]
        s = parts[2] if len(parts) > 2 else 0
    except Exception:
        return anchor_date + timedelta(days=day_offset)
    extra_days, h = divmod(max(0, h), 24)
    m = max(0, min(59, m))
    s = max(0, min(59, s))
    return anchor_date.replace(hour=h, minute=m, second=s, microsecond=0) + timedelta(days=day_offset + extra_days)


def resolve_next_departure_dt(anchor_dt: datetime, hhmmss: str | None, min_offset_min: int = 0) -> datetime:
    """Resolve a catalog HH:MM(:SS) timetable departure into the next upcoming IST datetime >= anchor_dt."""
    cand = _hhmmss_to_dt(anchor_dt, hhmmss, 0)
    floor = anchor_dt + timedelta(minutes=min_offset_min)
    while cand < floor:
        cand += timedelta(days=1)
    return cand


def find_connecting_trains_multi_hub(
    interchange_station: str,
    to_station: str = "",
    limit: int = 12,
    after_hhmm: str = "",
) -> list[dict[str, Any]]:
    """Find connecting trains at the interchange first, then sibling city hubs if needed."""
    ic = (interchange_station or "").strip().upper()
    hubs = INTERCHANGE_HUB_GROUPS.get(ic, [ic])
    seen: set[str] = set()
    combined: list[dict[str, Any]] = []
    for hub in hubs:
        for row in find_connecting_trains(hub, to_station, limit=limit, after_hhmm=after_hhmm):
            if row["number"] in seen:
                continue
            seen.add(row["number"])
            row["is_sibling_hub"] = hub not in expand_station_codes(ic)
            combined.append(row)
            if len(combined) >= limit:
                return combined
    return combined


def infer_priority_tier(train_type: str, train_name: str) -> str:
    txt = f"{train_type} {train_name}".upper()
    for kw in ("RAJDHANI", "SHATABDI", "VANDE", "DURONTO", "TEJAS", "GATIMAAN", "RAJ", "SHTB", "VB"):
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
    Construct a rich, schedule-accurate TrainTelemetry dict from the Indian Railways catalog,
    using commercial halts (never non-stopping passing points) and station code aliases.
    """
    info = get_train_with_stops(train_no, include_passing=True)
    if not info:
        return None
    tr = info["train"]
    raw_stops = info["stops"]
    if not raw_stops:
        return None

    b_cands = set(expand_station_codes(boarding_station))
    i_cands = set(expand_station_codes(interchange_station))
    stops = _commercial_halts(raw_stops, keep_codes=b_cands | i_cands)

    b_idx = next((idx for idx, s in enumerate(stops) if s["station_code"] in b_cands), 0) if b_cands else 0
    i_idx = (
        next((idx for idx, s in enumerate(stops) if s["station_code"] in i_cands and idx > b_idx), len(stops) - 1)
        if i_cands
        else len(stops) - 1
    )
    if i_idx <= b_idx:
        # Try matching interchange anywhere after stop 0 if boarding defaulted after interchange
        alt_i = next((idx for idx, s in enumerate(stops) if idx > 0 and s["station_code"] in i_cands), None) if i_cands else None
        if alt_i is not None:
            b_idx = 0
            i_idx = alt_i
        else:
            b_idx = 0
            i_idx = len(stops) - 1

    b_stop = stops[b_idx]
    i_stop = stops[i_idx]
    is_adjacent_leg = i_idx <= b_idx + 1
    prev_stop = b_stop if is_adjacent_leg else stops[max(b_idx, i_idx - 2)]
    next_stop = i_stop if is_adjacent_leg else stops[i_idx - 1]

    raw_arr = i_stop["arrival"] or i_stop["departure"] or tr["arrival"] or "22:00:00"
    sched_arr = _hhmmss_to_dt(now_ist, raw_arr, 0)
    if sched_arr <= now_ist - timedelta(minutes=30):
        sched_arr += timedelta(days=1)

    b_day = int(b_stop.get("day") or 1)
    p_day = int(prev_stop.get("day") or 1)
    i_day = int(i_stop.get("day") or 1)
    n_day = int(next_stop.get("day") or 1)

    b_sched_raw = b_stop["departure"] or b_stop["arrival"] or tr["departure"] or "08:00:00"
    p_sched_raw = prev_stop["departure"] or prev_stop["arrival"] or b_sched_raw
    n_sched_raw = next_stop["arrival"] or next_stop["departure"] or raw_arr

    base_day = now_ist.replace(hour=0, minute=0, second=0, microsecond=0)
    abs_i = _hhmmss_to_dt(base_day, raw_arr, i_day - 1)
    abs_b = _hhmmss_to_dt(base_day, b_sched_raw, b_day - 1)
    abs_p = _hhmmss_to_dt(base_day, p_sched_raw, p_day - 1)
    abs_n = _hhmmss_to_dt(base_day, n_sched_raw, n_day - 1)

    dur_b_to_i = max(30, int((abs_i - abs_b).total_seconds() // 60))
    dur_p_to_i = max(15, min(dur_b_to_i, int((abs_i - abs_p).total_seconds() // 60)))
    dur_n_to_i = dur_b_to_i if is_adjacent_leg else max(15, min(dur_b_to_i - 5, int((abs_i - abs_n).total_seconds() // 60)))

    boarding_sched = sched_arr - timedelta(minutes=dur_b_to_i)
    last_station_sched = sched_arr - timedelta(minutes=dur_p_to_i)
    next_station_sched = sched_arr if is_adjacent_leg else (sched_arr - timedelta(minutes=dur_n_to_i))

    ref_stop = b_stop if is_adjacent_leg else next_stop
    dist_km = int(
        round(
            haversine_km(
                ref_stop.get("lat"),
                ref_stop.get("lon"),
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
        "last_station_sched_iso": last_station_sched.isoformat(),
        "next_station_code": next_stop["station_code"],
        "next_station_sched_iso": next_station_sched.isoformat(),
        "reported_delay_min": int(reported_delay_min),
        "last_api_update_iso": (now_ist - timedelta(minutes=int(staleness_min))).isoformat(),
        "remaining_distance_km": max(15, dist_km),
        "remaining_slack_min": slack_min,
        "assigned_platform": assigned_platform,
        "boarded": bool(boarded),
    }


def find_early_intercept_hint(
    train_no: str,
    boarding_station: str,
    interchange_station: str,
    leg2_departure_station: str,
) -> str | None:
    """Compute a dynamic early-deboard shortcut if Train 1 has a halt 12-75 km before interchange."""
    info = get_train_with_stops(train_no)
    if not info:
        return None
    stops = info["stops"]
    b_cands = set(expand_station_codes(boarding_station))
    i_cands = set(expand_station_codes(interchange_station))
    b_idx = next((idx for idx, s in enumerate(stops) if s["station_code"] in b_cands), 0)
    i_idx = next((idx for idx, s in enumerate(stops) if s["station_code"] in i_cands and idx > b_idx), len(stops) - 1)
    if i_idx <= b_idx + 1:
        return None
    cand = stops[i_idx - 1]
    i_stop = stops[i_idx]
    rail_km = haversine_km(cand.get("lat"), cand.get("lon"), i_stop.get("lat"), i_stop.get("lon"))
    if not (12.0 <= rail_km <= 75.0):
        return None
    target = get_station(leg2_departure_station) or i_stop
    road_km = haversine_km(cand.get("lat"), cand.get("lon"), target.get("lat"), target.get("lon")) or rail_km
    est_cab_min = max(18, int(round((road_km * 1.25 / 32.0) * 60)) + 10)
    return (
        f"Early-Deboard Option: If Train {train_no} stalls on {interchange_station} outer approach, "
        f"deboarding at {cand['station_name']} ({cand['station_code']}, ~{int(round(road_km))} km away) "
        f"+ direct cab (~{est_cab_min}m) can bypass terminal crawl."
    )


def compute_dynamic_interstation_minutes(
    from_code: str,
    to_hub_or_code: str,
    clock_ist: datetime,
) -> tuple[int, int, str]:
    """
    Compute realistic station-to-station or station-to-bus-hub transfer time across ALL
    Indian stations using known ISBT matrices first, then Haversine coordinate distance.
    """
    fc = (from_code or "").strip().upper()
    tc = (to_hub_or_code or "").strip()
    clock_min = clock_ist.hour * 60 + clock_ist.minute
    is_night = clock_min >= 23 * 60 + 10 or clock_min < 5 * 60 + 30

    for cand in expand_station_codes(fc):
        for hub in CITY_BUS_HUBS.get(cand, []):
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
