from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from typing import Any

from .catalog import get_train_with_stops, haversine_km
from .north_india_data import IST


def fetch_external_live_rail(
    train_no: str,
    api_url: str = "",
    api_key: str = "",
    api_host: str = "",
) -> dict[str, Any] | None:
    """
    Optional live external rail running-status adapter (e.g. RapidAPI IRCTC / RailRadar / custom JSON).
    Normalizes response fields into {delay_min, current_station_code, next_station_code, source}.
    """
    url_tpl = (api_url or os.environ.get("EXTERNAL_RAIL_API_URL", "")).strip()
    key = (api_key or os.environ.get("EXTERNAL_RAIL_API_KEY", "")).strip()
    host = (api_host or os.environ.get("EXTERNAL_RAIL_API_HOST", "")).strip()

    if not (url_tpl and key):
        return None

    if "{train_no}" in url_tpl:
        url = url_tpl.format(train_no=urllib.parse.quote(train_no))
    elif "?" in url_tpl:
        url = f"{url_tpl}&trainNo={urllib.parse.quote(train_no)}"
    else:
        url = f"{url_tpl}?trainNo={urllib.parse.quote(train_no)}&startDay=1"

    headers = {"User-Agent": "FogMode/2.0", "Accept": "application/json"}
    if host:
        headers["x-rapidapi-key"] = key
        headers["x-rapidapi-host"] = host
    else:
        headers["Authorization"] = f"Bearer {key}"
        headers["x-api-key"] = key

    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None

    body = raw.get("body") or raw.get("data") or raw
    if not isinstance(body, dict):
        return None

    delay = body.get("delay_min") or body.get("delay") or body.get("late_mins")
    if isinstance(delay, str):
        digits = "".join(ch for ch in delay if ch.isdigit())
        delay = int(digits) if digits else None
    if not isinstance(delay, (int, float)):
        return None

    return {
        "delay_min": int(delay),
        "current_station_code": (body.get("current_station_code") or body.get("current_station") or "").strip().upper(),
        "next_station_code": (body.get("next_station_code") or body.get("upcoming_station") or "").strip().upper(),
        "source": "external_live_api",
    }


def sync_train_with_catalog(
    train: dict[str, Any],
    now: datetime,
    live_config: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """
    Sync a canonical train dict with:
    1. External live rail API (if configured in env or DynamoDB config)
    2. Real Indian Railways ordered stop schedule & Haversine coordinates from rail_catalog.db
    Returns (updated_train, sync_meta).
    """
    updated = dict(train)
    tno = str(updated.get("train_no", "")).strip()
    cfg = live_config or {}

    ext = fetch_external_live_rail(
        train_no=tno,
        api_url=cfg.get("api_url", ""),
        api_key=cfg.get("api_key", ""),
        api_host=cfg.get("api_host", ""),
    )

    catalog_info = None
    try:
        catalog_info = get_train_with_stops(tno)
    except Exception:
        catalog_info = None

    sync_source = "schedule_clock_sync"
    if catalog_info:
        updated["train_name"] = catalog_info["train"]["name"]
        stops = catalog_info["stops"]
        interchange = updated.get("interchange_station", "").upper()
        i_idx = next((i for i, s in enumerate(stops) if s["station_code"] == interchange), len(stops) - 1)
        i_stop = stops[i_idx]

        if ext:
            sync_source = "external_live_api"
            updated["reported_delay_min"] = ext["delay_min"]
            updated["last_api_update_iso"] = now.isoformat()
            cur_code = ext.get("current_station_code")
            if cur_code:
                c_idx = next((i for i, s in enumerate(stops) if s["station_code"] == cur_code), None)
                if c_idx is not None and c_idx < i_idx:
                    updated["last_station_code"] = stops[c_idx]["station_code"]
                    nxt = stops[min(i_idx, c_idx + 1)]
                    updated["next_station_code"] = nxt["station_code"]
                    updated["corridor_segment"] = f"{stops[c_idx]['station_code']}-{nxt['station_code']}"
                    updated["remaining_distance_km"] = max(
                        10,
                        int(
                            round(
                                haversine_km(
                                    stops[c_idx].get("lat"),
                                    stops[c_idx].get("lon"),
                                    i_stop.get("lat"),
                                    i_stop.get("lon"),
                                )
                            )
                        ),
                    )
        else:
            # Refresh wall-clock sync heartbeat without hiding staleness
            updated["polled_heartbeat_iso"] = now.isoformat()
    elif ext:
        sync_source = "external_live_api"
        updated["reported_delay_min"] = ext["delay_min"]
        updated["last_api_update_iso"] = now.isoformat()
    else:
        updated["polled_heartbeat_iso"] = now.isoformat()

    return updated, {
        "train_no": tno,
        "train_name": updated.get("train_name"),
        "sync_source": sync_source,
        "catalog_matched": bool(catalog_info),
        "stops_count": len(catalog_info["stops"]) if catalog_info else 0,
        "synced_at_iso": now.isoformat(),
    }
