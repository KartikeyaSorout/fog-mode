from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from typing import Any

from fog_core.engine import parse_iso
from fog_core.live_sync import sync_train_with_catalog
from fog_core.north_india_data import IST
from fog_core.store import FogStore

store = FogStore()


def _poll_one_train(train: dict[str, Any], now: datetime, live_cfg: dict[str, Any]) -> tuple[dict[str, Any], bool, str]:
    synced, meta = sync_train_with_catalog(train, now, live_cfg)
    if meta["sync_source"] == "external_live_api":
        return synced, True, "external_live_api"

    next_sched = parse_iso(synced["next_station_sched_iso"])
    last_upd = parse_iso(synced["last_api_update_iso"])
    staleness = max(0, int((now - last_upd).total_seconds() // 60))
    bucket = staleness // 15
    prev_bucket = int(train.get("last_stale_bucket", -1))
    if now > next_sched and staleness >= 15 and bucket > prev_bucket:
        synced["last_stale_bucket"] = bucket
        return synced, True, "stale_bucket_tick"
    return synced, False, "no_change"


def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    """
    EventBridge Scheduled Poller (runs every 5 min).
    Canonical deduplication via GSI1 (ENTITY#TRAIN):
    - Skips finished trains (>4h past scheduled arrival) and far-future trains (>14h away without live API).
    - Polls active trains concurrently in a bounded thread pool to avoid sequential API timeouts.
    """
    now = datetime.now(IST)
    live_cfg = store.get_live_sync_config()
    has_ext_api = bool(live_cfg.get("api_url") and live_cfg.get("api_key"))
    trains = store.list_active_trains()

    candidates: list[dict[str, Any]] = []
    for item in trains:
        train = dict(item.get("train", {}))
        if not train:
            continue
        sched_arr = parse_iso(train["scheduled_arrival_iso"])
        if now > sched_arr + timedelta(hours=4):
            continue
        if not has_ext_api and sched_arr - now > timedelta(hours=14):
            continue
        candidates.append(train)

    polled = len(candidates)
    updated = 0

    if candidates:
        with ThreadPoolExecutor(max_workers=min(6, len(candidates))) as pool:
            futs = [pool.submit(_poll_one_train, tr, now, live_cfg) for tr in candidates]
            for fut in as_completed(futs):
                try:
                    synced, should_write, _reason = fut.result()
                    if should_write:
                        store.put_train(synced)
                        updated += 1
                except Exception as exc:
                    print(json.dumps({"level": "warn", "poller_error": str(exc)}))

    store.log_event(
        "EVENTBRIDGE_POLL",
        {"source": event.get("source", "aws.events"), "active_trains_polled": polled, "updated": updated},
    )
    print(json.dumps({"metric": "fogmode_poll", "polled": polled, "updated": updated}))
    return {"polled": polled, "updated": updated}
