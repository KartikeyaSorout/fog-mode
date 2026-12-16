from __future__ import annotations

from datetime import datetime
from typing import Any

from fog_core.engine import parse_iso
from fog_core.live_sync import sync_train_with_catalog
from fog_core.north_india_data import IST
from fog_core.store import FogStore

store = FogStore()


def handler(event: dict[str, Any], _context: Any) -> dict[str, Any]:
    """
    EventBridge Scheduled Poller (runs every 5 min).
    Canonical deduplication: polls each unique active TRAIN# once regardless of passenger count,
    syncing against external live rail API (if configured) + the 5,208-train SQLite stop catalog.
    """
    now = datetime.now(IST)
    live_cfg = store.get_live_sync_config()
    trains = store.list_active_trains()
    polled = 0
    updated = 0

    for item in trains:
        train = dict(item.get("train", {}))
        if not train:
            continue
        polled += 1

        synced, meta = sync_train_with_catalog(train, now, live_cfg)
        if meta["sync_source"] == "external_live_api":
            store.put_train(synced)
            updated += 1
            continue

        next_sched = parse_iso(synced["next_station_sched_iso"])
        last_upd = parse_iso(synced["last_api_update_iso"])
        staleness = int((now - last_upd).total_seconds() // 60)
        if now > next_sched and staleness >= 15:
            store.put_train(synced)
            updated += 1

    store.log_event(
        "EVENTBRIDGE_POLL",
        {"source": event.get("source", "aws.events"), "active_trains_polled": polled, "updated": updated},
    )
    return {"polled": polled, "updated": updated}
