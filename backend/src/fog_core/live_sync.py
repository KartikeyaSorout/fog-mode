from __future__ import annotations

import ipaddress
import json
import os
import socket
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Any

from .catalog import expand_station_codes, get_train_with_stops, haversine_km


def validate_external_api_url(raw_url: str) -> tuple[bool, str]:
    """Validate optional external rail API URL to prevent SSRF against internal/metadata hosts."""
    url = (raw_url or "").strip()
    if not url:
        return True, ""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        return False, "Live rail API URL must use https:// with a valid hostname."
    host = parsed.hostname.lower()
    if host in ("localhost", "127.0.0.1", "0.0.0.0", "::1") or host.endswith(".local") or host.endswith(".internal"):
        return False, "Private or local hostnames are not allowed."
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return False, "Private or reserved IP addresses are not allowed."
    except ValueError:
        try:
            for info in socket.getaddrinfo(host, None):
                resolved = ipaddress.ip_address(info[4][0])
                if resolved.is_private or resolved.is_loopback or resolved.is_link_local or resolved.is_reserved:
                    return False, "Hostname resolves to a private/link-local address."
        except Exception:
            pass
    return True, ""


def _parse_int_field(val: Any) -> int | None:
    if isinstance(val, (int, float)):
        return int(val)
    if isinstance(val, str):
        digits = "".join(ch for ch in val if ch.isdigit())
        return int(digits) if digits else None
    return None


def normalize_external_rail_payload(raw: dict[str, Any]) -> dict[str, Any] | None:
    """
    Normalize multiple Indian Railways live API schemas (RapidAPI IRCTC, RailRadar,
    ConfirmTkt/ixigo, or custom JSON) into {delay_min, current_station_code, next_station_code, platform}.
    """
    body = raw.get("body") or raw.get("data") or raw
    if not isinstance(body, dict):
        return None

    delay = (
        _parse_int_field(body.get("delay_min"))
        or _parse_int_field(body.get("delay"))
        or _parse_int_field(body.get("late_mins"))
        or _parse_int_field(body.get("delayInMinutes"))
    )
    if delay is None and isinstance(body.get("current_station"), dict):
        delay = _parse_int_field(body["current_station"].get("delay"))
    if delay is None:
        return None

    cur_raw = body.get("current_station_code") or body.get("current_station")
    if isinstance(cur_raw, dict):
        cur_code = str(cur_raw.get("station_code") or cur_raw.get("code") or "").strip().upper()
        pf = _parse_int_field(cur_raw.get("platform_number") or cur_raw.get("platform"))
    else:
        cur_code = str(cur_raw or "").strip().upper()
        pf = _parse_int_field(body.get("platform_number") or body.get("platform"))

    nxt_raw = body.get("next_station_code") or body.get("upcoming_station")
    if isinstance(nxt_raw, dict):
        nxt_code = str(nxt_raw.get("station_code") or nxt_raw.get("code") or "").strip().upper()
    elif isinstance(body.get("upcoming_stations"), list) and body["upcoming_stations"]:
        first_up = body["upcoming_stations"][0]
        nxt_code = str(first_up.get("station_code") or first_up.get("code") or "").strip().upper() if isinstance(first_up, dict) else ""
    else:
        nxt_code = str(nxt_raw or "").strip().upper()

    return {
        "delay_min": max(0, delay),
        "current_station_code": cur_code,
        "next_station_code": nxt_code,
        "assigned_platform": pf,
        "source": "external_live_api",
    }


def fetch_external_live_rail(
    train_no: str,
    api_url: str = "",
    api_key: str = "",
    api_host: str = "",
) -> dict[str, Any] | None:
    """Optional live external rail running-status adapter."""
    url_tpl = (api_url or os.environ.get("EXTERNAL_RAIL_API_URL", "")).strip()
    key = (api_key or os.environ.get("EXTERNAL_RAIL_API_KEY", "")).strip()
    host = (api_host or os.environ.get("EXTERNAL_RAIL_API_HOST", "")).strip()

    if not (url_tpl and key):
        return None
    ok, _ = validate_external_api_url(url_tpl)
    if not ok:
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
        with urllib.request.urlopen(req, timeout=4) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None

    return normalize_external_rail_payload(raw)


def sync_train_with_catalog(
    train: dict[str, Any],
    now: datetime,
    live_config: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """
    Sync a canonical train dict with:
    1. External live rail API (if configured in env or DynamoDB config)
    2. Real Indian Railways ordered commercial-halt schedule & coordinates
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
        i_cands = set(expand_station_codes(updated.get("interchange_station", "")))
        i_idx = next((i for i, s in enumerate(stops) if s["station_code"] in i_cands), len(stops) - 1)
        i_stop = stops[i_idx]

        if ext:
            sync_source = "external_live_api"
            updated["reported_delay_min"] = ext["delay_min"]
            updated["last_api_update_iso"] = now.isoformat()
            if ext.get("assigned_platform") and updated.get("assigned_platform") is None:
                updated["assigned_platform"] = ext["assigned_platform"]
            cur_code = ext.get("current_station_code")
            if cur_code:
                c_cands = set(expand_station_codes(cur_code))
                c_idx = next((i for i, s in enumerate(stops) if s["station_code"] in c_cands), None)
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
            updated["polled_heartbeat_iso"] = now.isoformat()
    elif ext:
        sync_source = "external_live_api"
        updated["reported_delay_min"] = ext["delay_min"]
        updated["last_api_update_iso"] = now.isoformat()
        if ext.get("assigned_platform") and updated.get("assigned_platform") is None:
            updated["assigned_platform"] = ext["assigned_platform"]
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
