from __future__ import annotations

import os
import sys
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from fog_core.engine import evaluate_trip
from fog_core.models import BackupOption, CorridorProbe, Leg2Info, RefundTier, TrainTelemetry
from fog_core.north_india_data import IST, build_preset_scenarios


def _from_dict_scenario(sc: dict):
    t = TrainTelemetry(**sc["train"])
    l2_raw = dict(sc["leg2"])
    tiers = [RefundTier(**r) for r in l2_raw.pop("refund_tiers", [])]
    l2 = Leg2Info(**l2_raw, refund_tiers=tiers)
    probes = [CorridorProbe(**p) for p in sc["probes"]]
    backups = [BackupOption(**b) for b in sc["backups"]]
    return t, l2, probes, backups


class FogModeEngineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 12, 16, 22, 30, tzinfo=IST)
        self.scenarios = build_preset_scenarios(self.now)

    def test_silent_fog_trap_dead_reckoning_and_cutoff_trigger(self) -> None:
        t, l2, probes, backups = _from_dict_scenario(self.scenarios["silent_fog_trap"])
        ev = evaluate_trip("t-1", t, l2, probes, backups, "standard_luggage", now=self.now)

        # Reported delay was 25m, but next_station_sched was 75m ago -> implied >= 75m
        self.assertGreaterEqual(ev.implied_min_delay_min, 75)
        self.assertTrue(ev.is_stale)
        self.assertGreater(ev.probe_drag_min, 0)
        # Arrival crosses 23:10 Metro cutoff -> night fog cab regime!
        self.assertIn("Night", ev.transfer_regime)
        self.assertEqual(ev.action, "ACT_BEFORE_CUTOFF")
        self.assertLessEqual(len(ev.sms_payload), 320)
        self.assertTrue(any(b["recommended_safety"] == "SAFE_POST_P90" for b in ev.viable_backups))

    def test_dont_panic_book_two_sided_recovery_waits(self) -> None:
        t, l2, probes, backups = _from_dict_scenario(self.scenarios["dont_panic_recover"])
        ev = evaluate_trip("t-2", t, l2, probes, backups, "solo_light", now=self.now)

        # Two-sided Leg 2 delay (+55m) + PNR linking prevents panic booking
        self.assertIn(ev.action, ("WAIT", "WATCH_CLOSELY"))
        self.assertNotIn(ev.action, ("RECOVER_NOW", "ACT_BEFORE_CUTOFF", "ACT_SCARCITY"))
        self.assertLess(ev.miss_probability, 0.55)

    def test_burn_rate_scarcity_triggers_act_scarcity(self) -> None:
        t, l2, probes, backups = _from_dict_scenario(self.scenarios["burn_rate_cliff"])
        # Push cutoff out of immediate 30m window so aggregate scarcity rule is tested directly
        l2.refund_tiers = [
            RefundTier(cutoff_iso=(self.now + timedelta(minutes=75)).isoformat(), refund_inr=840, label="75% Cutoff")
        ]
        ev = evaluate_trip("t-3", t, l2, probes, backups, "family_elders", now=self.now)

        self.assertEqual(ev.total_viable_seats, 4)
        self.assertEqual(ev.action, "ACT_SCARCITY")
        self.assertIsNotNone(ev.time_to_sellout_min)
        self.assertLessEqual(ev.time_to_sellout_min, 45)

    def test_preboard_over_3h_tdr_rescue(self) -> None:
        t, l2, probes, backups = _from_dict_scenario(self.scenarios["preboard_tdr_rescue"])
        ev = evaluate_trip("t-4", t, l2, probes, backups, "solo_light", now=self.now)

        self.assertEqual(ev.action, "PREBOARD_TDR_RESCUE")
        self.assertGreaterEqual(ev.implied_min_delay_min, 180)
        self.assertTrue(any(b["recommended_safety"] == "DIRECT_ORIGIN" for b in ev.viable_backups))

    def test_sunk_cost_holds_instead_of_panic_cancelling(self) -> None:
        t, l2, probes, backups = _from_dict_scenario(self.scenarios["silent_fog_trap"])
        # Move cutoff into the past (already non-refundable) & boost backup seats so no scarcity
        l2.refund_tiers = [
            RefundTier(cutoff_iso=(self.now - timedelta(minutes=15)).isoformat(), refund_inr=1160, label="Expired")
        ]
        for b in backups:
            b.seats_left = 18
            b.burn_rate_per_hr = 1.0
        # Keep Leg 1 delay moderate so it's TIGHT/UNCERTAIN, not BROKEN
        t.next_station_sched_iso = (self.now - timedelta(minutes=38)).isoformat()
        t.reported_delay_min = 38
        t.last_api_update_iso = (self.now - timedelta(minutes=10)).isoformat()
        probes = []

        ev = evaluate_trip("t-5", t, l2, probes, backups, "solo_light", now=self.now)
        self.assertTrue(ev.is_sunk_cost)
        self.assertEqual(ev.recoverable_refund_inr, 0)
        self.assertIn(ev.action, ("WAIT", "WATCH_CLOSELY"))

    def test_hysteresis_prevents_ping_pong_downgrade(self) -> None:
        t, l2, probes, backups = _from_dict_scenario(self.scenarios["dont_panic_recover"])
        # Margin worst is modest (< 15 min) -> with previous_state='TIGHT' and recovery_streak=0, keep TIGHT
        t.reported_delay_min = 82
        ev = evaluate_trip(
            "t-6",
            t,
            l2,
            probes,
            backups,
            "solo_light",
            now=self.now,
            previous_state="TIGHT",
            recovery_streak=0,
        )
        if ev.margin_worst_min < 15:
            self.assertNotEqual(ev.physical_state, "SAFE")

    def test_from_dict_ignores_poller_extra_fields(self) -> None:
        raw = dict(self.scenarios["silent_fog_trap"]["train"])
        raw["polled_heartbeat_iso"] = self.now.isoformat()
        raw["unknown_future_field"] = "safe"
        t = TrainTelemetry.from_dict(raw)
        self.assertEqual(t.train_no, raw["train_no"])
        self.assertEqual(t.polled_heartbeat_iso, self.now.isoformat())

    def test_real_rail_catalog_search_stops_and_connections(self) -> None:
        db_file = r"C:\Users\Kartikeya\.gemini\antigravity\brain\fefc1b87-f63a-4eb9-9af1-20282a65b5f5\scratch\rail_compiled\rail_catalog.db"
        if not os.path.exists(db_file):
            self.skipTest("Local rail_catalog.db not built")
        os.environ["LOCAL_RAIL_DB"] = db_file
        from fog_core.catalog import (
            build_train_telemetry_from_catalog,
            compute_dynamic_interstation_minutes,
            find_connecting_trains,
            get_train_with_stops,
            search_stations,
            search_trains,
        )

        st = search_stations("Varanasi", limit=10)
        self.assertTrue(any(s["code"] == "BSB" for s in st))

        tr = search_trains("12301", limit=10)
        self.assertTrue(any(t["number"] == "12301" for t in tr))

        info = get_train_with_stops("12301")
        self.assertIsNotNone(info)
        codes = [s["station_code"] for s in info["stops"]]
        self.assertIn("HWH", codes)
        self.assertIn("NDLS", codes)

        tel = build_train_telemetry_from_catalog("12301", "CNB", "NDLS", self.now, reported_delay_min=40, staleness_min=35)
        self.assertIsNotNone(tel)
        self.assertEqual(tel["interchange_station"], "NDLS")
        self.assertEqual(tel["priority_tier"], "PREMIUM")
        self.assertGreater(tel["remaining_distance_km"], 0)

        conns = find_connecting_trains("NDLS", "JP", limit=10)
        self.assertGreater(len(conns), 0)

        tmin, tmax, regime = compute_dynamic_interstation_minutes("NDLS", "NZM", self.now)
        self.assertGreater(tmax, tmin)
        self.assertIn("nizamuddin", regime.lower())

    def test_ota_fare_comparison_and_redirect_links(self) -> None:
        from fog_core.fare_compare import build_ota_comparison

        train_cmp = build_ota_comparison("train", "12002", "NDLS", "JP", 850, self.now.isoformat())
        providers = {o["provider"]: o for o in train_cmp["offers"]}
        for expected in ("IRCTC", "EaseMyTrip", "MakeMyTrip", "Goibibo", "ixigo", "ConfirmTkt"):
            self.assertIn(expected, providers)
            self.assertTrue(providers[expected]["redirect_url"].startswith("https://"))
        self.assertEqual(train_cmp["lowest_total_inr"], train_cmp["offers"][0]["total_inr"])

        bus_cmp = build_ota_comparison("bus", "ZING-1", "NDLS", "Chandigarh", 1080, self.now.isoformat(), "ISBT Kashmiri Gate")
        bus_providers = {o["provider"]: o for o in bus_cmp["offers"]}
        for expected in ("redBus", "AbhiBus", "EaseMyTrip Bus", "MakeMyTrip Bus", "Goibibo Bus", "Paytm Travel"):
            self.assertIn(expected, bus_providers)
            self.assertTrue(bus_providers[expected]["redirect_url"].startswith("https://"))


if __name__ == "__main__":
    unittest.main()
