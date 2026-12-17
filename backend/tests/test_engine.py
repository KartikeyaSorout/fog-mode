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
        from fog_core.catalog import (
            build_train_telemetry_from_catalog,
            compute_dynamic_interstation_minutes,
            find_connecting_trains,
            get_catalog_stats,
            get_train_with_stops,
            infer_station_profile,
            resolve_next_departure_dt,
            search_stations,
            search_trains,
        )

        stats = get_catalog_stats()
        self.assertGreaterEqual(stats["stations"], 30)
        self.assertGreaterEqual(stats["trains"], 20)

        st = search_stations("Varanasi", limit=10)
        self.assertTrue(any(s["code"] == "BSB" for s in st))

        tr = search_trains("12301", limit=10)
        self.assertTrue(any(t["number"] == "12301" for t in tr))

        info = get_train_with_stops("12301")
        self.assertIsNotNone(info)
        codes = [s["station_code"] for s in info["stops"]]
        self.assertIn("HWH", codes)
        self.assertIn("NDLS", codes)

        # In full DataMeet catalog 12301 may include intermediate non-commercial/technical stops before NDLS
        tel = build_train_telemetry_from_catalog("12301", "CNB", "NDLS", self.now, reported_delay_min=40, staleness_min=35)
        self.assertIsNotNone(tel)
        self.assertEqual(tel["interchange_station"], "NDLS")
        self.assertLessEqual(tel["next_station_sched_iso"], tel["scheduled_arrival_iso"])
        self.assertEqual(tel["priority_tier"], "PREMIUM")
        self.assertGreater(tel["remaining_distance_km"], 0)

        conns = find_connecting_trains("NDLS", "JP", limit=10)
        self.assertGreater(len(conns), 0)
        resolved = resolve_next_departure_dt(self.now, conns[0]["dep_time"])
        self.assertGreaterEqual(resolved, self.now)

        prof = infer_station_profile("HWH")
        self.assertGreaterEqual(prof["platforms"], 8)

        tmin, tmax, regime = compute_dynamic_interstation_minutes("NDLS", "NZM", self.now)
        self.assertGreater(tmax, tmin)
        self.assertIn("nizamuddin", regime.lower())

    def test_hysteresis_recovery_streak_and_alert_suppression(self) -> None:
        t, l2, probes, backups = _from_dict_scenario(self.scenarios["dont_panic_recover"])
        # Watch closely should suppress interrupting SNS alerts
        ev_watch = evaluate_trip("t-h1", t, l2, probes, backups, "solo_light", now=self.now)
        if ev_watch.action == "WATCH_CLOSELY":
            self.assertEqual(ev_watch.alert_channel, "IN_APP")
            self.assertFalse(ev_watch.alert_worthy)

        # Make connection safely catchable (borderline margin_worst < 15) and verify raw_physical_state == SAFE
        t.reported_delay_min = 0
        l2.live_delay_min = 12
        probes = []
        ev_streak1 = evaluate_trip(
            "t-h2", t, l2, probes, backups, "solo_light",
            now=self.now, previous_state="TIGHT", recovery_streak=0,
        )
        self.assertEqual(ev_streak1.raw_physical_state, "SAFE")
        ev_streak2 = evaluate_trip(
            "t-h2", t, l2, probes, backups, "solo_light",
            now=self.now, previous_state="TIGHT", recovery_streak=2,
        )
        self.assertEqual(ev_streak2.physical_state, "SAFE")

    def test_non_stop_mid_section_fog_creep_and_future_probe_guard(self) -> None:
        t, l2, _, backups = _from_dict_scenario(self.scenarios["dont_panic_recover"])
        t.next_station_sched_iso = (self.now + timedelta(minutes=70)).isoformat()
        t.reported_delay_min = 20
        t.last_api_update_iso = (self.now - timedelta(minutes=50)).isoformat()
        valid_probes = [
            CorridorProbe(segment=t.corridor_segment, probe_train_no="12309", observed_added_delay_min=60, recorded_at_iso=(self.now - timedelta(minutes=10)).isoformat())
        ]
        future_probes = [
            CorridorProbe(segment=t.corridor_segment, probe_train_no="12309", observed_added_delay_min=120, recorded_at_iso=(self.now + timedelta(minutes=30)).isoformat())
        ]
        ev_creep = evaluate_trip("t-ms", t, l2, valid_probes, backups, "solo_light", now=self.now)
        self.assertGreater(ev_creep.implied_min_delay_min, 20)
        ev_future = evaluate_trip("t-fut", t, l2, future_probes, backups, "solo_light", now=self.now)
        self.assertEqual(ev_future.probe_drag_min, 0)

    def test_catchable_fog_delayed_backup_and_platform_reassignment(self) -> None:
        t, l2, probes, backups = _from_dict_scenario(self.scenarios["silent_fog_trap"])
        t.assigned_platform = None
        l2.departure_station = t.interchange_station
        # Put a backup just before safe cutoff, but delayed +65m in fog -> still catchable!
        delayed_backup = BackupOption(
            service_id="12015-DELAYED",
            mode="train",
            service_name="Ajmer Shatabdi (Delayed in Fog)",
            origin_hub="NDLS",
            dest_city="Chandigarh",
            departure_iso=(self.now + timedelta(minutes=275)).isoformat(),
            fare_inr=780,
            seats_left=9,
            burn_rate_per_hr=1.5,
            availability_tag="CURR_AVBL",
            transfer_from_interchange="Same Station NDLS",
            live_delay_min=65,
        )
        ev = evaluate_trip("t-pf", t, l2, probes, [delayed_backup] + backups, "standard_luggage", now=self.now)
        self.assertTrue(ev.platform_reassignment_risk)
        self.assertTrue(any(b["recommended_safety"] == "CATCHABLE_FOG_DELAYED" for b in ev.viable_backups))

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

    def test_12215_commercial_halts_station_aliases_and_vande_bharat(self) -> None:
        from fog_core.catalog import (
            build_train_telemetry_from_catalog,
            find_connecting_trains,
            get_train_with_stops,
            search_stations,
            search_trains,
        )

        # 12215 must resolve clean commercial halts (not 240 passing waypoints like KHAR/STC)
        info_12215 = get_train_with_stops("12215")
        self.assertIsNotNone(info_12215)
        self.assertLessEqual(len(info_12215["stops"]), 25)
        tel_12215 = build_train_telemetry_from_catalog("12215", "DEC", "BDTS", self.now)
        self.assertIsNotNone(tel_12215)
        self.assertEqual(tel_12215["boarding_station"], "DEC")
        self.assertEqual(tel_12215["interchange_station"], "BDTS")
        self.assertNotIn(tel_12215["next_station_code"], ("KHAR", "STC", "VLP", "ADH"))

        # Modern renamed codes (PRYJ <-> ALD, CSMT <-> CSTM) must resolve in search & connections
        st_pryj = search_stations("Prayagraj", limit=10)
        self.assertTrue(any(s["code"] in ("PRYJ", "ALD") for s in st_pryj))
        conns_pryj = find_connecting_trains("PRYJ", "NDLS", limit=10, after_hhmm="18:00:00")
        self.assertGreater(len(conns_pryj), 0)

        # Post-2020 Vande Bharat overlay must be searchable and buildable
        vb = search_trains("22436", limit=5)
        self.assertTrue(any(t["number"] == "22436" for t in vb))
        tel_vb = build_train_telemetry_from_catalog("22436", "NDLS", "BSB", self.now)
        self.assertIsNotNone(tel_vb)
        self.assertEqual(tel_vb["priority_tier"], "PREMIUM")

    def test_per_hub_backup_feasibility_and_irctc_auto_charting_cliff(self) -> None:
        t, l2, probes, _ = _from_dict_scenario(self.scenarios["dont_panic_recover"])
        # Sibling hub backup at ANVT departs too soon to survive cross-city night cab transfer (~45m)
        tight_sibling_backup = BackupOption(
            service_id="15557-ANVT",
            mode="train",
            service_name="Amrit Bharat from ANVT",
            origin_hub="ANVT",
            dest_city="Jaipur",
            departure_iso=(self.now + timedelta(minutes=215)).isoformat(),
            fare_inr=720,
            seats_left=8,
            burn_rate_per_hr=2.0,
            availability_tag="SIBLING_HUB",
            transfer_from_interchange="City Hub Transfer -> ANVT",
        )
        t.reported_delay_min = 90
        t.next_station_sched_iso = (self.now - timedelta(minutes=90)).isoformat()
        ev = evaluate_trip("t-hub", t, l2, probes, [tight_sibling_backup], "standard_luggage", now=self.now)
        self.assertFalse(
            any(b["service_id"] == "15557-ANVT" and b["recommended_safety"] == "SAFE_POST_P90" for b in ev.viable_backups)
        )

        # Auto IRCTC T-4h charting cliff when refund_tiers omitted on CNF train
        l2.pnr_linked = False
        l2.refund_tiers = []
        l2.scheduled_dep_iso = (self.now + timedelta(hours=4, minutes=20)).isoformat()
        ev_chart = evaluate_trip("t-chart", t, l2, probes, [], "standard_luggage", now=self.now)
        self.assertFalse(ev_chart.is_sunk_cost)
        self.assertIn("Charting", ev_chart.next_cutoff_label or "")
        self.assertIsNotNone(ev_chart.minutes_to_cutoff)
        self.assertLessEqual(ev_chart.minutes_to_cutoff, 25)

    def test_full_16k_catalog_search_and_hf_stop_parser(self) -> None:
        from fog_core.catalog import (
            _parse_hf_schedule_csv,
            build_train_telemetry_from_catalog,
            find_connecting_trains,
            get_catalog_stats,
            search_trains,
        )

        # Synthetic HF CSV sample verifies halts_here=1 filter, dedup, origin arrival=None, terminus departure=None
        sample_csv = "\n".join([
            "date,train_no,train_name,train_type,seq,station_code,halts_here,sch_arrival,sch_arrival_date,sch_departure,sch_departure_date,act_arrival,act_arrival_date,act_departure,act_departure_date,delay_arrival_min,delay_departure_min,platform,distance_km,lat,lng,departed,reported,reported_at",
            "2020-01-26,22439,VANDE BHARAT EX,MEX,0,NDLS,1,06:00,26 Jan 2020,06:00,26 Jan 2020,,,,,,,,,,,0,0,",
            "2020-01-26,22439,VANDE BHARAT EX,MEX,35,UMB,1,08:08,26 Jan 2020,08:10,26 Jan 2020,,,,,,,,,,,0,0,",
            "2020-01-26,22439,VANDE BHARAT EX,MEX,98,BBMN,0,12:31,26 Jan 2020,12:31,26 Jan 2020,,,,,,,,,,,0,0,",
            "2020-01-26,22439,VANDE BHARAT EX,MEX,99,JAT,1,12:38,26 Jan 2020,12:40,26 Jan 2020,,,,,,,,,,,0,0,",
            "2020-01-26,22439,VANDE BHARAT EX,MEX,,VJPJ,0,12:24,26 Jan 2020,12:24,26 Jan 2020,,,,,,,,,,,0,0,",
            "2020-01-26,22439,VANDE BHARAT EX,MEX,98,JAT,1,12:43,26 Jan 2020,12:45,26 Jan 2020,,,,,,,,,,,0,0,",
            "2020-01-26,22439,VANDE BHARAT EX,MEX,106,SVDK,1,14:20,26 Jan 2020,14:20,26 Jan 2020,,,,,,,,,,,0,0,",
        ])
        parsed = _parse_hf_schedule_csv(sample_csv, "22439")
        codes = [s["station_code"] for s in parsed]
        self.assertEqual(codes, ["NDLS", "UMB", "JAT", "SVDK"])
        self.assertIsNone(parsed[0]["arrival"])
        self.assertIsNone(parsed[-1]["departure"])

        stats = get_catalog_stats()
        if stats["trains"] >= 10000:
            self.assertGreaterEqual(stats["trains"], 16000)
            for num in ("22439", "22221", "20501", "20901", "15557", "01001"):
                hits = search_trains(num, limit=10)
                self.assertTrue(any(h["number"] == num for h in hits), f"Missing train {num} in search_trains")
            tel_22439 = build_train_telemetry_from_catalog("22439", "NDLS", "SVDK", self.now)
            self.assertIsNotNone(tel_22439)
            self.assertEqual(tel_22439["boarding_station"], "NDLS")
            self.assertEqual(tel_22439["interchange_station"], "SVDK")
            conns_katra = find_connecting_trains("NDLS", "SVDK", limit=15)
            self.assertTrue(any(c["number"] == "22439" for c in conns_katra))

    def test_starter_schedule_priority_delayed_run_and_valid_abhibus_links(self) -> None:
        from fog_core.catalog import build_train_telemetry_from_catalog, get_train_with_stops
        from fog_core.fare_compare import build_ota_comparison

        # Curated starter timings must override stale SQLite rows (12301 & 12215)
        info_12215 = get_train_with_stops("12215")
        self.assertEqual(info_12215["train"]["departure"], "08:55:00")
        self.assertEqual(info_12215["train"]["arrival"], "07:35:00")
        jp_stop = next(s for s in info_12215["stops"] if s["station_code"] == "JP")
        self.assertEqual(jp_stop["arrival"], "13:25:00")

        # Delayed train still en-route today must keep today's run instead of jumping +1 day
        now_late = datetime(2026, 12, 17, 13, 45, tzinfo=IST)
        tel_delayed = build_train_telemetry_from_catalog("12215", "DEE", "JP", now_late, reported_delay_min=60)
        self.assertTrue(tel_delayed["scheduled_arrival_iso"].startswith("2026-12-17T13:25:00"))

        # AbhiBus and Goibibo links must resolve to live working formats (never 404 *-to-*-bus-tickets)
        bus_cmp = build_ota_comparison("bus", "ZING", "NDLS", "Chandigarh", 900, now_late.isoformat(), "ISBT Kashmiri Gate")
        abhi = next(o for o in bus_cmp["offers"] if o["provider"] == "AbhiBus")
        self.assertEqual(abhi["redirect_url"], "https://www.abhibus.com/buses/36/Delhi-Chandigarh")
        fallback_cmp = build_ota_comparison("bus", "BUS-1", "SVDK", "UnknownTown", 700, now_late.isoformat(), "Katra")
        abhi_fb = next(o for o in fallback_cmp["offers"] if o["provider"] == "AbhiBus")
        self.assertEqual(abhi_fb["redirect_url"], "https://www.abhibus.com/bus-ticket-booking")

        train_cmp = build_ota_comparison("train", "12057-CURR", "NDLS", "Chandigarh Jn", 620, now_late.isoformat())
        tr_urls = {o["provider"]: o["redirect_url"] for o in train_cmp["offers"]}
        self.assertEqual(tr_urls["EaseMyTrip"], "https://www.easemytrip.com/railways/12057-train/")
        self.assertEqual(tr_urls["ixigo"], "https://www.ixigo.com/trains/12057")
        self.assertEqual(tr_urls["Goibibo"], "https://www.goibibo.com/trains/delhi-to-chandigarh-trains/")
        self.assertIn("srcStn=NDLS", tr_urls["MakeMyTrip"])
        self.assertIn("destStn=CDG", tr_urls["MakeMyTrip"])
        self.assertIn("date=20261217", tr_urls["MakeMyTrip"])

        bus_deep = build_ota_comparison("bus", "ZING", "NDLS", "Chandigarh Jn", 900, now_late.isoformat(), "ISBT Kashmiri Gate")
        b_urls = {o["provider"]: o["redirect_url"] for o in bus_deep["offers"]}
        self.assertEqual(b_urls["EaseMyTrip Bus"], "https://www.easemytrip.com/bus/delhi-to-chandigarh-bus-tickets/")
        self.assertEqual(b_urls["Paytm Travel"], "https://tickets.paytm.com/bus/delhi-to-chandigarh-booking")
        self.assertEqual(b_urls["Goibibo Bus"], "https://www.goibibo.com/buses/delhi-to-chandigarh-bus-tickets/")
        self.assertEqual(b_urls["MakeMyTrip Bus"], "https://www.makemytrip.com/bus-tickets/delhi-chandigarh-bus.html")


if __name__ == "__main__":
    unittest.main()
