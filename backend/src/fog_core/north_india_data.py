from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

IST = timezone(timedelta(hours=5, minutes=30))

MOBILITY_MULTIPLIERS: dict[str, float] = {
    "solo_light": 1.0,
    "standard_luggage": 1.2,
    "family_elders": 1.55,
}

# Station & multimodal transfer matrix grounded in North India hubs
STATION_META: dict[str, dict[str, Any]] = {
    "NDLS": {
        "name": "New Delhi (NDLS)",
        "platforms": 16,
        "same_pf_walk_min": 6,
        "cross_fob_walk_min": 21,
        "unknown_pf_range": (8, 22),
    },
    "ANVT": {
        "name": "Anand Vihar Terminal (ANVT)",
        "platforms": 7,
        "same_pf_walk_min": 6,
        "cross_fob_walk_min": 14,
        "unknown_pf_range": (6, 15),
    },
    "NZM": {
        "name": "Hazrat Nizamuddin (NZM)",
        "platforms": 7,
        "same_pf_walk_min": 6,
        "cross_fob_walk_min": 15,
        "unknown_pf_range": (6, 15),
    },
    "JP": {
        "name": "Jaipur Junction (JP)",
        "platforms": 7,
        "same_pf_walk_min": 5,
        "cross_fob_walk_min": 13,
        "unknown_pf_range": (5, 14),
    },
    "CNB": {
        "name": "Kanpur Central (CNB)",
        "platforms": 10,
        "same_pf_walk_min": 6,
        "cross_fob_walk_min": 17,
        "unknown_pf_range": (7, 18),
    },
}

# Inter-station links with day (Metro/auto) vs late-night fog cab regime
# Metro Yellow/Blue lines generally shut down ~23:10 -> 05:30
INTERSTATION_LINKS: dict[tuple[str, str], dict[str, Any]] = {
    ("NDLS", "ISBT Kashmiri Gate"): {
        "day_range": (18, 25),
        "day_label": "Delhi Metro Yellow Line (Chawri Bazar -> Kashmere Gate)",
        "night_range": (32, 52),
        "night_label": "Night Auto/Cab via Ring Rd (Metro closed 23:10-05:30 + fog)",
        "metro_start_min": 5 * 60 + 30,
        "metro_end_min": 23 * 60 + 10,
    },
    ("NDLS", "Majnu ka Tila"): {
        "day_range": (25, 35),
        "day_label": "Metro Yellow Line -> Vidhan Sabha + E-Rickshaw",
        "night_range": (30, 48),
        "night_label": "Night Cab in Outer Ring Rd fog",
        "metro_start_min": 5 * 60 + 30,
        "metro_end_min": 23 * 60 + 0,
    },
    ("NDLS", "Dhaula Kuan"): {
        "day_range": (20, 28),
        "day_label": "Airport Express Metro (New Delhi -> Dhaula Kuan)",
        "night_range": (28, 44),
        "night_label": "Night Cab via Sardar Patel Marg (fog slowdown)",
        "metro_start_min": 5 * 60 + 30,
        "metro_end_min": 23 * 60 + 15,
    },
    ("NDLS", "ANVT"): {
        "day_range": (34, 44),
        "day_label": "Metro Yellow -> Blue Line to Anand Vihar",
        "night_range": (38, 58),
        "night_label": "Cross-Yamuna Night Cab in dense fog",
        "metro_start_min": 5 * 60 + 30,
        "metro_end_min": 23 * 60 + 0,
    },
    ("ANVT", "ISBT Anand Vihar"): {
        "day_range": (8, 13),
        "day_label": "24x7 Skywalk to Kaushambi / Anand Vihar ISBT",
        "night_range": (10, 16),
        "night_label": "24x7 Skywalk (well-lit pedestrian bridge)",
        "metro_start_min": 0,
        "metro_end_min": 24 * 60,
    },
    ("NZM", "ISBT Sarai Kale Khan"): {
        "day_range": (10, 16),
        "day_label": "Pedestrian exit / E-rickshaw to Sarai Kale Khan ISBT",
        "night_range": (14, 24),
        "night_label": "Night Auto to Sarai Kale Khan ISBT",
        "metro_start_min": 5 * 60 + 30,
        "metro_end_min": 23 * 60 + 0,
    },
    ("JP", "Sindhi Camp ISBT"): {
        "day_range": (11, 18),
        "day_label": "Jaipur Metro / Auto to Sindhi Camp",
        "night_range": (16, 26),
        "night_label": "Night Auto to Sindhi Camp Bus Stand",
        "metro_start_min": 6 * 60 + 0,
        "metro_end_min": 22 * 60 + 30,
    },
}

EARLIER_INTERCEPT_HINTS: dict[tuple[str, str], str] = {
    ("NDLS", "ISBT Kashmiri Gate"): (
        "If Train 1 stalls at Ghaziabad (GZB) outer signal, deboarding at GZB + direct cab via NH-9/GT Rd can beat a 45-min NDLS terminal crawl."
    ),
    ("NDLS", "ISBT Anand Vihar"): (
        "Deboard early at Ghaziabad (GZB) or Anand Vihar (ANVT) if your train halts there — Kaushambi/Anand Vihar ISBT is 10 min away."
    ),
    ("NDLS", "Dhaula Kuan"): (
        "If arriving from West/Jaipur route, deboard at Delhi Cantt (DEC) — Dhaula Kuan Volvo pickup is 12 min away."
    ),
}


def _iso(base: datetime, offset_min: int) -> str:
    return (base + timedelta(minutes=offset_min)).astimezone(IST).isoformat()


def build_preset_scenarios(now: datetime | None = None) -> dict[str, dict[str, Any]]:
    """
    Build 4 realistic North India winter fog demo scenarios anchored dynamically to `now`
    so every live hackathon run has crisp, time-accurate cutoffs and timestamps.
    """
    ref = (now or datetime.now(IST)).astimezone(IST).replace(second=0, microsecond=0)

    # Scenario 1: Silent Fog Trap (12301 Rajdhani -> Zingbus Volvo to Chandigarh)
    # Scheduled NDLS arrival was 19:55; let's anchor relative to `ref`:
    # Say ref is current time, Train 1 sched arrival is +95 min from now,
    # next station Tundla (TDL) sched pass was 70 min ago, feed updated 68 min ago with stale "+25m",
    # Leg 2 Zingbus leaves in +155 min (2h35m from now), refund cliff is in +22 min!
    s1_sched_arr = ref + timedelta(minutes=95)
    s1_bus_dep = ref + timedelta(minutes=215)
    s1 = {
        "scenario_id": "silent_fog_trap",
        "title": "Silent Fog Blackout (CNB-TDL)",
        "subtitle": "12301 Howrah-NDLS Rajdhani -> Zingbus Volvo (Chandigarh)",
        "tag": "STALE DATA + NIGHT METRO CLIFF",
        "mobility_profile": "standard_luggage",
        "train": {
            "train_no": "12301",
            "train_name": "Howrah - New Delhi Rajdhani Exp",
            "run_date": ref.strftime("%Y-%m-%d"),
            "corridor_segment": "CNB-TDL",
            "priority_tier": "PREMIUM",
            "origin_station": "HWH",
            "interchange_station": "NDLS",
            "boarding_station": "CNB",
            "boarding_sched_iso": _iso(ref, -240),
            "scheduled_arrival_iso": s1_sched_arr.isoformat(),
            "last_station_code": "ETW",
            "next_station_code": "TDL",
            "next_station_sched_iso": _iso(ref, -75),
            "reported_delay_min": 25,
            "last_api_update_iso": _iso(ref, -68),
            "remaining_distance_km": 204,
            "remaining_slack_min": 35,
            "assigned_platform": None,
            "boarded": True,
        },
        "probes": [
            {"segment": "CNB-TDL", "probe_train_no": "12423", "observed_added_delay_min": 55, "recorded_at_iso": _iso(ref, -18)},
            {"segment": "CNB-TDL", "probe_train_no": "12309", "observed_added_delay_min": 65, "recorded_at_iso": _iso(ref, -9)},
            {"segment": "CNB-TDL", "probe_train_no": "12801", "observed_added_delay_min": 75, "recorded_at_iso": _iso(ref, -4)},
        ],
        "leg2": {
            "leg2_type": "bus",
            "service_id": "ZB-CDG-2315",
            "service_name": "Zingbus Maxx Volvo AC (NDLS/Kashmiri Gate -> Chandigarh)",
            "departure_station": "ISBT Kashmiri Gate",
            "destination_city": "Chandigarh",
            "scheduled_dep_iso": s1_bus_dep.isoformat(),
            "live_delay_min": 5,
            "recoverable_slack_min": 0,
            "ticket_fare_inr": 1450,
            "ticket_status": "BUS_FLEX",
            "pnr_linked": False,
            "assigned_platform": None,
            "refund_tiers": [
                {"cutoff_iso": _iso(ref, 22), "refund_inr": 1160, "label": "80% Bus Refund Cliff"},
                {"cutoff_iso": _iso(ref, 85), "refund_inr": 435, "label": "30% Late Cancel Cliff"},
            ],
        },
        "backups": [
            {
                "service_id": "HRTC-0145",
                "mode": "bus",
                "service_name": "HRTC Himsuta Volvo (ISBT Kashmiri Gate -> Chandigarh)",
                "origin_hub": "ISBT Kashmiri Gate",
                "dest_city": "Chandigarh",
                "departure_iso": _iso(ref, 285),
                "fare_inr": 1080,
                "seats_left": 6,
                "burn_rate_per_hr": 4.0,
                "availability_tag": "VOLVO_AC",
                "transfer_from_interchange": "Night Cab (~35m in fog)",
            },
            {
                "service_id": "12057-CURR",
                "mode": "train",
                "service_name": "Jan Shatabdi Exp (NDLS -> Chandigarh)",
                "origin_hub": "NDLS",
                "dest_city": "Chandigarh",
                "departure_iso": _iso(ref, 410),
                "fare_inr": 620,
                "seats_left": 14,
                "burn_rate_per_hr": 2.0,
                "availability_tag": "CURR_AVBL",
                "transfer_from_interchange": "Same Station NDLS",
            },
            {
                "service_id": "NEUGO-0050",
                "mode": "bus",
                "service_name": "NueGo EV Sleeper (Kashmiri Gate -> Chandigarh)",
                "origin_hub": "ISBT Kashmiri Gate",
                "dest_city": "Chandigarh",
                "departure_iso": _iso(ref, 250),
                "fare_inr": 1190,
                "seats_left": 4,
                "burn_rate_per_hr": 3.0,
                "availability_tag": "EV_AC",
                "transfer_from_interchange": "Night Cab",
            },
        ],
    }

    # Scenario 2: Don't Panic-Book (Two-Sided Recovery + Leg 2 Delay + PNR Link)
    s2 = {
        "scenario_id": "dont_panic_recover",
        "title": "Don't Panic-Book (Two-Sided Fog)",
        "subtitle": "12417 Prayagraj Exp -> 12015 Ajmer Shatabdi (NDLS)",
        "tag": "FALSE ALARM PROTECTION",
        "mobility_profile": "solo_light",
        "train": {
            "train_no": "12417",
            "train_name": "Prayagraj - New Delhi Express",
            "run_date": ref.strftime("%Y-%m-%d"),
            "corridor_segment": "ALD-CNB",
            "priority_tier": "EXPRESS",
            "origin_station": "PRYJ",
            "interchange_station": "NDLS",
            "boarding_station": "CNB",
            "boarding_sched_iso": _iso(ref, -210),
            "scheduled_arrival_iso": _iso(ref, 85),
            "last_station_code": "ALJN",
            "next_station_code": "GZB",
            "next_station_sched_iso": _iso(ref, 35),
            "reported_delay_min": 65,
            "last_api_update_iso": _iso(ref, -6),
            "remaining_distance_km": 126,
            "remaining_slack_min": 48,
            "assigned_platform": 6,
            "boarded": True,
        },
        "probes": [
            {"segment": "ALD-CNB", "probe_train_no": "12311", "observed_added_delay_min": 10, "recorded_at_iso": _iso(ref, -12)},
        ],
        "leg2": {
            "leg2_type": "train",
            "service_id": "12015",
            "service_name": "New Delhi - Ajmer Shatabdi Exp",
            "departure_station": "NDLS",
            "destination_city": "Jaipur",
            "scheduled_dep_iso": _iso(ref, 145),
            "live_delay_min": 55,
            "recoverable_slack_min": 10,
            "ticket_fare_inr": 1320,
            "ticket_status": "CNF",
            "pnr_linked": True,
            "assigned_platform": 8,
            "refund_tiers": [
                {"cutoff_iso": _iso(ref, 145), "refund_inr": 1320, "label": "Linked PNR 3h Post-Arrival TDR"},
            ],
        },
        "backups": [
            {
                "service_id": "RSRTC-VOLVO-02",
                "mode": "bus",
                "service_name": "RSRTC Volvo AC (Dhaula Kuan -> Jaipur)",
                "origin_hub": "Dhaula Kuan",
                "dest_city": "Jaipur",
                "departure_iso": _iso(ref, 240),
                "fare_inr": 920,
                "seats_left": 24,
                "burn_rate_per_hr": 1.5,
                "availability_tag": "VOLVO_AC",
                "transfer_from_interchange": "Airport Metro 24m",
            }
        ],
    }

    # Scenario 3: Midnight Bus Seat Burn-Rate Cliff (12555 Gorakhdham -> Dehradun)
    s3 = {
        "scenario_id": "burn_rate_cliff",
        "title": "Seat Burn-Rate Cliff (Train Dump)",
        "subtitle": "12555 Gorakhdham Exp -> UTC Volvo (Dehradun)",
        "tag": "AGGREGATE SCARCITY TRIGGER",
        "mobility_profile": "family_elders",
        "train": {
            "train_no": "12555",
            "train_name": "Gorakhdham Superfast Express",
            "run_date": ref.strftime("%Y-%m-%d"),
            "corridor_segment": "LKO-MB",
            "priority_tier": "EXPRESS",
            "origin_station": "GKP",
            "interchange_station": "NDLS",
            "boarding_station": "LKO",
            "boarding_sched_iso": _iso(ref, -300),
            "scheduled_arrival_iso": _iso(ref, 60),
            "last_station_code": "MB",
            "next_station_code": "GZB",
            "next_station_sched_iso": _iso(ref, -42),
            "reported_delay_min": 45,
            "last_api_update_iso": _iso(ref, -35),
            "remaining_distance_km": 162,
            "remaining_slack_min": 25,
            "assigned_platform": None,
            "boarded": True,
        },
        "probes": [
            {"segment": "LKO-MB", "probe_train_no": "12229", "observed_added_delay_min": 50, "recorded_at_iso": _iso(ref, -14)},
            {"segment": "LKO-MB", "probe_train_no": "14207", "observed_added_delay_min": 60, "recorded_at_iso": _iso(ref, -7)},
        ],
        "leg2": {
            "leg2_type": "bus",
            "service_id": "UTC-DDN-2240",
            "service_name": "Uttarakhand Transport Volvo (Kashmiri Gate -> Dehradun)",
            "departure_station": "ISBT Kashmiri Gate",
            "destination_city": "Dehradun",
            "scheduled_dep_iso": _iso(ref, 190),
            "live_delay_min": 0,
            "recoverable_slack_min": 0,
            "ticket_fare_inr": 1120,
            "ticket_status": "BUS_FLEX",
            "pnr_linked": False,
            "assigned_platform": None,
            "refund_tiers": [
                {"cutoff_iso": _iso(ref, 18), "refund_inr": 840, "label": "75% UTC Bus Cutoff"},
            ],
        },
        "backups": [
            {
                "service_id": "FLX-DDN-01",
                "mode": "bus",
                "service_name": "FlixBus AC Sleeper (Kashmiri Gate -> Dehradun)",
                "origin_hub": "ISBT Kashmiri Gate",
                "dest_city": "Dehradun",
                "departure_iso": _iso(ref, 325),
                "fare_inr": 1299,
                "seats_left": 2,
                "burn_rate_per_hr": 10.0,
                "availability_tag": "SLEEPER_AC",
                "transfer_from_interchange": "Night Cab (~40m)",
            },
            {
                "service_id": "12055-DDN",
                "mode": "train",
                "service_name": "Dehradun Jan Shatabdi (NDLS -> DDN)",
                "origin_hub": "NDLS",
                "dest_city": "Dehradun",
                "departure_iso": _iso(ref, 365),
                "fare_inr": 580,
                "seats_left": 2,
                "burn_rate_per_hr": 4.0,
                "availability_tag": "CURR_AVBL",
                "transfer_from_interchange": "Same Station NDLS",
            },
        ],
    }

    # Scenario 4: Pre-Boarding >3h TDR Rescue (12393 Sampoorna Kranti)
    s4 = {
        "scenario_id": "preboard_tdr_rescue",
        "title": "Pre-Boarding >3h TDR Rescue",
        "subtitle": "12393 Sampoorna Kranti -> RSRTC Bus (Jaipur)",
        "tag": "100% ORIGIN REFUND BEFORE BOARDING",
        "mobility_profile": "solo_light",
        "train": {
            "train_no": "12393",
            "train_name": "Sampoorna Kranti Superfast Exp",
            "run_date": ref.strftime("%Y-%m-%d"),
            "corridor_segment": "PNBE-CNB",
            "priority_tier": "EXPRESS",
            "origin_station": "RJPB",
            "interchange_station": "NDLS",
            "boarding_station": "CNB",
            "boarding_sched_iso": _iso(ref, 45),
            "scheduled_arrival_iso": _iso(ref, 380),
            "last_station_code": "PRYJ",
            "next_station_code": "CNB",
            "next_station_sched_iso": _iso(ref, -155),
            "reported_delay_min": 195,
            "last_api_update_iso": _iso(ref, -10),
            "remaining_distance_km": 435,
            "remaining_slack_min": 30,
            "assigned_platform": None,
            "boarded": False,
        },
        "probes": [
            {"segment": "PNBE-CNB", "probe_train_no": "12303", "observed_added_delay_min": 45, "recorded_at_iso": _iso(ref, -20)},
        ],
        "leg2": {
            "leg2_type": "bus",
            "service_id": "RSRTC-JP-0600",
            "service_name": "RSRTC Goldline Volvo (Dhaula Kuan -> Jaipur)",
            "departure_station": "Dhaula Kuan",
            "destination_city": "Jaipur",
            "scheduled_dep_iso": _iso(ref, 430),
            "live_delay_min": 0,
            "recoverable_slack_min": 0,
            "ticket_fare_inr": 950,
            "ticket_status": "BUS_FLEX",
            "pnr_linked": False,
            "assigned_platform": None,
            "refund_tiers": [
                {"cutoff_iso": _iso(ref, 190), "refund_inr": 760, "label": "80% Bus Refund Cutoff"},
            ],
        },
        "backups": [
            {
                "service_id": "DIRECT-CNB-JP",
                "mode": "bus",
                "service_name": "UPSRTC Direct Shatabdi AC (Kanpur -> Jaipur)",
                "origin_hub": "CNB",
                "dest_city": "Jaipur",
                "departure_iso": _iso(ref, 90),
                "fare_inr": 1150,
                "seats_left": 11,
                "burn_rate_per_hr": 2.0,
                "availability_tag": "DIRECT_ORIGIN",
                "transfer_from_interchange": "Direct from Origin City (skip NDLS!)",
            }
        ],
    }

    return {
        "silent_fog_trap": s1,
        "dont_panic_recover": s2,
        "burn_rate_cliff": s3,
        "preboard_tdr_rescue": s4,
    }
