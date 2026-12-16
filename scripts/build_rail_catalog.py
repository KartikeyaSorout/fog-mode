"""
Build a compact, indexed SQLite catalog (`rail_catalog.db.gz`) from DataMeet Indian Railways JSONs
(8,990 stations, 5,208 trains, and full ordered station schedules).
"""
from __future__ import annotations

import gzip
import json
import os
import pathlib
import shutil
import sqlite3
import sys

ROOT_DIR = pathlib.Path(__file__).resolve().parent.parent
RAW_DIR = pathlib.Path(os.environ.get("RAIL_RAW_DIR", ROOT_DIR / "data" / "rail_raw"))
OUT_DIR = pathlib.Path(os.environ.get("RAIL_OUT_DIR", ROOT_DIR / "data" / "rail_compiled"))


def parse_hm_minutes(val: object) -> int:
    if not val:
        return 0
    try:
        return int(val)
    except Exception:
        return 0


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    db_path = OUT_DIR / "rail_catalog.db"
    gz_path = OUT_DIR / "rail_catalog.db.gz"
    if db_path.exists():
        db_path.unlink()

    print("Loading stations.json...")
    st_data = json.loads((RAW_DIR / "stations.json").read_text(encoding="utf-8"))
    print("Loading trains.json...")
    tr_data = json.loads((RAW_DIR / "trains.json").read_text(encoding="utf-8"))
    print("Loading schedules.json...")
    sc_data = json.loads((RAW_DIR / "schedules.json").read_text(encoding="utf-8"))

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.executescript(
        """
        PRAGMA journal_mode = OFF;
        PRAGMA synchronous = OFF;
        CREATE TABLE stations (
            code TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            state TEXT,
            zone TEXT,
            lat REAL,
            lon REAL
        );
        CREATE TABLE trains (
            number TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            train_type TEXT,
            zone TEXT,
            from_code TEXT,
            from_name TEXT,
            to_code TEXT,
            to_name TEXT,
            departure TEXT,
            arrival TEXT,
            distance INTEGER,
            duration_min INTEGER
        );
        CREATE TABLE stops (
            train_number TEXT NOT NULL,
            seq INTEGER NOT NULL,
            station_code TEXT NOT NULL,
            station_name TEXT NOT NULL,
            arrival TEXT,
            departure TEXT,
            day INTEGER,
            PRIMARY KEY (train_number, seq)
        );
        """
    )

    station_rows = []
    seen_st = set()
    for feat in st_data.get("features", []):
        props = feat.get("properties") or {}
        code = (props.get("code") or "").strip().upper()
        if not code or code in seen_st:
            continue
        seen_st.add(code)
        coords = (feat.get("geometry") or {}).get("coordinates") or [None, None]
        lon = float(coords[0]) if len(coords) > 0 and coords[0] is not None else None
        lat = float(coords[1]) if len(coords) > 1 and coords[1] is not None else None
        station_rows.append(
            (
                code,
                (props.get("name") or code).strip(),
                (props.get("state") or "").strip(),
                (props.get("zone") or "").strip(),
                lat,
                lon,
            )
        )
    cur.executemany("INSERT INTO stations VALUES (?, ?, ?, ?, ?, ?)", station_rows)

    train_rows = []
    seen_tr = set()
    for feat in tr_data.get("features", []):
        props = feat.get("properties") or {}
        num = str(props.get("number") or "").strip()
        if not num or num in seen_tr:
            continue
        seen_tr.add(num)
        dur_h = parse_hm_minutes(props.get("duration_h"))
        dur_m = parse_hm_minutes(props.get("duration_m"))
        dist = parse_hm_minutes(props.get("distance"))
        train_rows.append(
            (
                num,
                (props.get("name") or num).strip(),
                (props.get("type") or "Exp").strip(),
                (props.get("zone") or "").strip(),
                (props.get("from_station_code") or "").strip().upper(),
                (props.get("from_station_name") or "").strip(),
                (props.get("to_station_code") or "").strip().upper(),
                (props.get("to_station_name") or "").strip(),
                (props.get("departure") or "").strip(),
                (props.get("arrival") or "").strip(),
                dist,
                dur_h * 60 + dur_m,
            )
        )
    cur.executemany("INSERT INTO trains VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", train_rows)

    # Group schedules by train_number preserving natural stop order
    seq_by_train: dict[str, int] = {}
    stop_rows = []
    for row in sc_data:
        tnum = str(row.get("train_number") or "").strip()
        scode = (row.get("station_code") or "").strip().upper()
        if not tnum or not scode:
            continue
        seq = seq_by_train.get(tnum, 0) + 1
        seq_by_train[tnum] = seq
        arr = None if str(row.get("arrival")) in ("None", "null", "") else str(row.get("arrival")).strip()
        dep = None if str(row.get("departure")) in ("None", "null", "") else str(row.get("departure")).strip()
        day = parse_hm_minutes(row.get("day")) or 1
        stop_rows.append(
            (
                tnum,
                seq,
                scode,
                (row.get("station_name") or scode).strip(),
                arr,
                dep,
                day,
            )
        )
    cur.executemany("INSERT INTO stops VALUES (?, ?, ?, ?, ?, ?, ?)", stop_rows)

    cur.executescript(
        """
        CREATE INDEX idx_stations_name ON stations(name);
        CREATE INDEX idx_trains_name ON trains(name);
        CREATE INDEX idx_trains_from_to ON trains(from_code, to_code);
        CREATE INDEX idx_stops_station ON stops(station_code, train_number);
        VACUUM;
        """
    )
    conn.commit()
    conn.close()

    with open(db_path, "rb") as f_in, gzip.open(gz_path, "wb", compresslevel=9) as f_out:
        shutil.copyfileobj(f_in, f_out)

    print(
        f"Built catalog: {len(station_rows)} stations, {len(train_rows)} trains, {len(stop_rows)} stops"
    )
    print(f"Uncompressed: {db_path.stat().st_size / 1e6:.2f} MB | Gzipped: {gz_path.stat().st_size / 1e6:.2f} MB")


if __name__ == "__main__":
    main()
