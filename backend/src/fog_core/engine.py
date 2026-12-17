from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .fare_compare import build_ota_comparison
from .models import (
    ActionRecommendation,
    BackupOption,
    CorridorProbe,
    Leg2Info,
    PhysicalState,
    RefundTier,
    TrainTelemetry,
    TripEvaluation,
)
from .north_india_data import (
    EARLIER_INTERCEPT_HINTS,
    INTERSTATION_LINKS,
    IST,
    MOBILITY_MULTIPLIERS,
    STATION_META,
)


def parse_iso(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        return dt.replace(tzinfo=IST)
    return dt.astimezone(IST)


def compute_implied_delay_and_eta(
    train: TrainTelemetry,
    probes: list[CorridorProbe],
    now: datetime,
) -> dict[str, Any]:
    """
    Compute wall-clock dead-reckoning lower bound, mid-section fog creep,
    upstream corridor probe drag, and asymmetric [P10, P50, P90] arrival timestamps.
    """
    last_upd = parse_iso(train.last_api_update_iso)
    staleness_min = max(0, int((now - last_upd).total_seconds() // 60))

    next_sched = parse_iso(train.next_station_sched_iso)
    wall_clock_overdue = 0
    if now > next_sched:
        wall_clock_overdue = int((now - next_sched).total_seconds() // 60)

    # Probe-train corridor radar (recent 2 hours on same segment, excluding future-dated probes)
    recent_probes = [
        p
        for p in probes
        if p.segment == train.corridor_segment
        and 0 <= (now - parse_iso(p.recorded_at_iso)).total_seconds() <= 7200
    ]
    if recent_probes:
        drags = sorted(p.observed_added_delay_min for p in recent_probes)
        avg_probe = sum(drags) / len(drags)
        p90_probe = drags[min(len(drags) - 1, int(0.85 * len(drags)))]
    else:
        avg_probe = 0.0
        p90_probe = 0.0

    # Non-stop mid-section creep: if feed froze >=25m before next_sched while probes stall
    mid_section_creep = 0
    if wall_clock_overdue == 0 and staleness_min >= 25 and avg_probe >= 20:
        mid_section_creep = int(round(min(avg_probe * 0.5, staleness_min * 0.45)))

    implied_min_delay = max(
        train.reported_delay_min,
        wall_clock_overdue,
        train.reported_delay_min + mid_section_creep,
    )

    tier_weight = 0.65 if train.priority_tier == "PREMIUM" else 1.0
    dist_factor = min(1.0, max(0.25, train.remaining_distance_km / 180.0))
    stale_boost = 1.15 if staleness_min >= 30 else 0.75

    probe_drag_expected = int(round(avg_probe * tier_weight * dist_factor * stale_boost))
    probe_drag_p90 = int(round(p90_probe * tier_weight * max(0.5, dist_factor)))

    # Timetable recovery slack shrinks once train is in final <60km terminal approach
    approach_factor = 0.35 if train.remaining_distance_km < 60 else 1.0
    max_recoverable = int(
        round(
            train.remaining_slack_min
            * (0.70 if train.priority_tier == "PREMIUM" else 0.45)
            * approach_factor
        )
    )

    p10_delay = max(0, implied_min_delay - max_recoverable)
    stale_median_drag = int(round(max(0, staleness_min - 20) * 0.22))
    stale_p90_drag = int(round(max(0, staleness_min - 15) * 0.55))

    p50_delay = max(
        p10_delay + 5,
        implied_min_delay + max(0, probe_drag_expected - int(max_recoverable * 0.3)) + stale_median_drag,
    )
    overtake_risk = 22 if (train.priority_tier == "EXPRESS" and train.remaining_distance_km > 80) else 10
    p90_delay = max(
        p50_delay + 18,
        implied_min_delay + probe_drag_p90 + stale_p90_drag + overtake_risk,
    )

    sched_arr = parse_iso(train.scheduled_arrival_iso)
    return {
        "staleness_min": staleness_min,
        "is_stale": staleness_min >= 30,
        "implied_min_delay_min": implied_min_delay,
        "probe_drag_min": probe_drag_expected,
        "p10_delay_min": p10_delay,
        "p50_delay_min": p50_delay,
        "p90_delay_min": p90_delay,
        "uncertainty_min": max(0, p90_delay - p10_delay),
        "eta_p10": sched_arr + timedelta(minutes=p10_delay),
        "eta_p50": sched_arr + timedelta(minutes=p50_delay),
        "eta_p90": sched_arr + timedelta(minutes=p90_delay),
    }


def _hub_matches_interchange(hub_code: str, interchange_code: str) -> bool:
    h = (hub_code or "").strip().upper()
    ic = (interchange_code or "").strip().upper()
    if h == ic:
        return True
    try:
        from .catalog import expand_station_codes

        return h in expand_station_codes(ic)
    except Exception:
        return False


def compute_transfer_window(
    interchange_station: str,
    leg2_type: str,
    departure_station: str,
    assigned_platform: int | None,
    arrival_clock_ist: datetime,
    mobility_profile: str,
    leg1_platform: int | None,
    leg1_delay_min: int = 0,
    probe_drag_min: int = 0,
    crowd_level: str = "normal",
) -> dict[str, Any]:
    """
    Context-aware stochastic transfer distribution [P10, P50, P90]:
    - Infers station platform complexity across all 8,990 Indian stations via catalog stop density
    - Models exact platform pair vs unknown-platform right-skew + late-train platform swap risk
    - Models Metro day window vs late-night fog cab regime + FOB crowd bunching
    - Applies mobility multiplier + operator boarding cutoff buffer
    """
    mult = MOBILITY_MULTIPLIERS.get(mobility_profile, 1.2)
    deboard_min = 4 if mobility_profile == "solo_light" else 6
    boarding_cutoff = 10 if leg2_type == "train" else 15
    clock_min = arrival_clock_ist.hour * 60 + arrival_clock_ist.minute
    platform_reassignment_risk = False

    same_station = _hub_matches_interchange(departure_station, interchange_station)
    if same_station:
        stn = STATION_META.get(interchange_station)
        if not stn:
            try:
                from .catalog import infer_station_profile

                stn = infer_station_profile(interchange_station)
            except Exception:
                stn = {
                    "name": interchange_station,
                    "platforms": 6,
                    "same_pf_walk_min": 6,
                    "cross_fob_walk_min": 14,
                    "unknown_pf_range": (6, 15),
                }
        if leg1_platform is not None and assigned_platform is not None:
            pf_diff = abs(leg1_platform - assigned_platform)
            if pf_diff <= 1:
                walk_min, walk_max = stn["same_pf_walk_min"], stn["same_pf_walk_min"] + 3
                walk_mid = walk_min + 1
                regime = f"Adjacent Platform (PF {leg1_platform} -> PF {assigned_platform})"
            else:
                scaled = int(
                    round(
                        stn["same_pf_walk_min"]
                        + (pf_diff / max(1, stn["platforms"] - 1))
                        * (stn["cross_fob_walk_min"] - stn["same_pf_walk_min"])
                    )
                )
                walk_min, walk_mid, walk_max = max(7, scaled - 2), scaled + 1, scaled + 5
                regime = f"Cross-FOB Walk (PF {leg1_platform} -> PF {assigned_platform})"
            if leg1_delay_min >= 75 and stn["platforms"] >= 6:
                platform_reassignment_risk = True
                walk_max += 5
        else:
            walk_min, walk_max = stn["unknown_pf_range"]
            walk_mid = int(round(walk_min + 0.6 * (walk_max - walk_min)))
            if leg1_delay_min >= 45 and stn["platforms"] >= 6:
                platform_reassignment_risk = True
                walk_max += 4
            regime = f"Same-Station FOB Range (PF TBD at {interchange_station})"
    else:
        link = INTERSTATION_LINKS.get((interchange_station, departure_station))
        if link:
            in_metro_window = link["metro_start_min"] <= clock_min <= link["metro_end_min"]
            if in_metro_window:
                walk_min, walk_max = link["day_range"]
                regime = link["day_label"]
            else:
                walk_min, walk_max = link["night_range"]
                regime = link["night_label"]
        else:
            try:
                from .catalog import compute_dynamic_interstation_minutes

                walk_min, walk_max, regime = compute_dynamic_interstation_minutes(
                    interchange_station,
                    departure_station,
                    arrival_clock_ist,
                )
            except Exception:
                is_night = clock_min >= 23 * 60 or clock_min < 5 * 60 + 30
                walk_min, walk_max = (32, 52) if is_night else (22, 34)
                regime = "Night Fog Cab/Auto" if is_night else "City Transit Transfer"
        walk_mid = int(round((walk_min + walk_max) / 2))

    bunching = probe_drag_min >= 25 and (clock_min >= 22 * 60 or clock_min < 8 * 60 + 30)
    crowd_extra_mid = 4 if crowd_level == "heavy" else (2 if bunching else 0)
    crowd_extra_max = 9 if crowd_level == "heavy" else (4 if bunching else 0)

    t_p10 = int(round(deboard_min + walk_min * mult + boarding_cutoff))
    t_p50 = max(t_p10 + 1, int(round(deboard_min + (walk_mid + crowd_extra_mid) * mult + boarding_cutoff)))
    t_p90 = max(t_p50 + 2, int(round(deboard_min + (walk_max + crowd_extra_max) * mult + boarding_cutoff)))
    return {
        "min_min": t_p10,
        "expected_min": t_p50,
        "max_min": t_p90,
        "p10_min": t_p10,
        "p50_min": t_p50,
        "p90_min": t_p90,
        "platform_reassignment_risk": platform_reassignment_risk,
        "regime": regime,
        "breakdown": {
            "deboard_min": deboard_min,
            "transit_raw_range": [walk_min, walk_max],
            "mobility_multiplier": mult,
            "boarding_buffer_min": boarding_cutoff,
            "crowd_extra_max_min": crowd_extra_max,
            "platform_reassignment_risk": platform_reassignment_risk,
        },
    }


def compute_miss_probability(margin_best: int, margin_mid: int, margin_worst: int) -> float:
    """
    Smooth calibrated miss probability over [margin_worst, margin_mid, margin_best].
    margin > 0 means caught; margin <= 0 means missed.
    """
    if margin_best <= 0:
        return 0.97
    if margin_worst >= 20:
        return 0.03
    if margin_worst >= 0:
        return round(0.03 + 0.19 * (1.0 - margin_worst / 20.0), 3)
    if margin_mid >= 0:
        span = max(1, margin_mid - margin_worst)
        frac = (0 - margin_worst) / span
        return round(min(0.56, 0.22 + 0.34 * frac), 3)
    span = max(1, margin_best - margin_mid)
    frac = (0 - margin_mid) / span
    return round(min(0.95, 0.56 + 0.39 * frac), 3)


def _derive_irctc_tiers(leg2: Leg2Info) -> list[RefundTier]:
    """Auto-derive standard Indian Railways T-4h charting & T-12h cancellation cliffs when unspecified."""
    if leg2.refund_tiers:
        return leg2.refund_tiers
    if leg2.leg2_type != "train" or leg2.ticket_status not in ("CNF", "RAC"):
        return []
    dep = parse_iso(leg2.scheduled_dep_iso)
    fare = max(0, int(leg2.ticket_fare_inr))
    if fare <= 0:
        return []
    charting_dt = dep - timedelta(hours=4)
    half_dt = dep - timedelta(hours=12)
    clerkage = min(fare, 240 if fare >= 600 else 120)
    tiers = [
        RefundTier(
            cutoff_iso=half_dt.isoformat(),
            refund_inr=max(0, fare - clerkage),
            label="IRCTC >12h Tier (Flat Clerkage Only)",
        ),
        RefundTier(
            cutoff_iso=charting_dt.isoformat(),
            refund_inr=max(0, int(round(fare * 0.5))),
            label="IRCTC T-4h Charting Cliff (50% -> Rs.0 Sunk)",
        ),
    ]
    return tiers


def evaluate_refund_cliffs(leg2: Leg2Info, now: datetime) -> dict[str, Any]:
    """Determine recoverable refund now and time until next financial cliff."""
    if leg2.pnr_linked and leg2.leg2_type == "train":
        return {
            "recoverable_refund_inr": leg2.ticket_fare_inr,
            "next_cutoff_iso": leg2.scheduled_dep_iso,
            "next_cutoff_label": "IRCTC Linked PNR (100% 3h Post-Arrival TDR)",
            "minutes_to_cutoff": None,
            "is_sunk_cost": False,
            "future_tiers": [],
        }

    tiers = _derive_irctc_tiers(leg2)
    future_tiers: list[tuple[datetime, RefundTier]] = []
    for tier in tiers:
        dt = parse_iso(tier.cutoff_iso)
        if dt > now:
            future_tiers.append((dt, tier))
    future_tiers.sort(key=lambda x: x[0])

    if not future_tiers:
        if leg2.ticket_status == "WL":
            return {
                "recoverable_refund_inr": leg2.ticket_fare_inr,
                "next_cutoff_iso": None,
                "next_cutoff_label": "WL Auto-Refund on Charting",
                "minutes_to_cutoff": None,
                "is_sunk_cost": False,
                "future_tiers": [],
            }
        return {
            "recoverable_refund_inr": 0,
            "next_cutoff_iso": None,
            "next_cutoff_label": "Chart Prepared / Refund Cutoff Passed (Sunk Cost)",
            "minutes_to_cutoff": None,
            "is_sunk_cost": True,
            "future_tiers": [],
        }

    next_dt, next_tier = future_tiers[0]
    mins_left = max(1, int((next_dt - now).total_seconds() // 60))
    return {
        "recoverable_refund_inr": next_tier.refund_inr,
        "next_cutoff_iso": next_tier.cutoff_iso,
        "next_cutoff_label": next_tier.label,
        "minutes_to_cutoff": mins_left,
        "is_sunk_cost": next_tier.refund_inr <= 0,
        "future_tiers": future_tiers,
    }


def evaluate_backups(
    backups: list[BackupOption],
    eta_p50: datetime,
    eta_p90: datetime,
    xfer_min: int,
    xfer_max: int,
    interchange_station: str = "",
    mobility_profile: str = "standard_luggage",
    leg1_platform: int | None = None,
    leg1_delay_min: int = 0,
    probe_drag_min: int = 0,
    crowd_level: str = "normal",
) -> dict[str, Any]:
    """
    Filter backups using per-hub physical transfer times so users NEVER book a sibling-hub
    or bus backup they physically cannot reach in time.
    """
    viable: list[dict[str, Any]] = []
    hub_xfer_cache: dict[tuple[str, str], tuple[int, int]] = {}

    for b in backups:
        if b.seats_left <= 0:
            continue

        if not interchange_station or _hub_matches_interchange(b.origin_hub, interchange_station):
            b_xfer_min, b_xfer_max = xfer_min, xfer_max
        else:
            cache_key = (b.mode, b.origin_hub)
            if cache_key not in hub_xfer_cache:
                hx = compute_transfer_window(
                    interchange_station=interchange_station,
                    leg2_type=b.mode,
                    departure_station=b.origin_hub,
                    assigned_platform=None,
                    arrival_clock_ist=eta_p50,
                    mobility_profile=mobility_profile,
                    leg1_platform=leg1_platform,
                    leg1_delay_min=leg1_delay_min,
                    probe_drag_min=probe_drag_min,
                    crowd_level=crowd_level,
                )
                hub_xfer_cache[cache_key] = (hx["p10_min"], hx["p90_min"])
            b_xfer_min, b_xfer_max = hub_xfer_cache[cache_key]

        safe_cutoff = eta_p90 + timedelta(minutes=b_xfer_max)
        risky_cutoff = eta_p50 + timedelta(minutes=b_xfer_min)
        window_end = safe_cutoff + timedelta(hours=5)

        dep = parse_iso(b.departure_iso)
        min_effective_dep = dep + timedelta(minutes=max(0, b.live_delay_min - 10))
        is_direct = b.availability_tag == "DIRECT_ORIGIN"

        if is_direct or (dep >= safe_cutoff and dep <= window_end):
            item = b.to_dict()
            item["recommended_safety"] = "DIRECT_ORIGIN" if is_direct else "SAFE_POST_P90"
            item["effective_departure_iso"] = (dep + timedelta(minutes=b.live_delay_min)).isoformat()
            item["minutes_after_p90"] = int((dep - safe_cutoff).total_seconds() // 60)
            item["required_transfer_max_min"] = b_xfer_max
            item["ota_comparison"] = build_ota_comparison(
                mode=b.mode,
                service_id=b.service_id,
                from_code=b.origin_hub,
                to_city_or_code=b.dest_city,
                base_fare_inr=b.fare_inr,
                dep_iso=b.departure_iso,
                from_hub=b.origin_hub,
            )
            viable.append(item)
        elif b.live_delay_min >= 20 and min_effective_dep >= safe_cutoff and min_effective_dep <= window_end:
            item = b.to_dict()
            item["recommended_safety"] = "CATCHABLE_FOG_DELAYED"
            item["effective_departure_iso"] = (dep + timedelta(minutes=b.live_delay_min)).isoformat()
            item["minutes_after_p90"] = int((min_effective_dep - safe_cutoff).total_seconds() // 60)
            item["required_transfer_max_min"] = b_xfer_max
            item["transfer_from_interchange"] = f"{b.transfer_from_interchange} (+{b.live_delay_min}m delayed — catchable)"
            item["ota_comparison"] = build_ota_comparison(
                mode=b.mode,
                service_id=b.service_id,
                from_code=b.origin_hub,
                to_city_or_code=b.dest_city,
                base_fare_inr=b.fare_inr,
                dep_iso=b.departure_iso,
                from_hub=b.origin_hub,
            )
            viable.append(item)
        elif dep >= risky_cutoff and dep < safe_cutoff:
            item = b.to_dict()
            item["recommended_safety"] = "RISKY_POST_P50"
            item["effective_departure_iso"] = (dep + timedelta(minutes=b.live_delay_min)).isoformat()
            item["minutes_after_p90"] = int((dep - safe_cutoff).total_seconds() // 60)
            item["required_transfer_max_min"] = b_xfer_max
            item["ota_comparison"] = build_ota_comparison(
                mode=b.mode,
                service_id=b.service_id,
                from_code=b.origin_hub,
                to_city_or_code=b.dest_city,
                base_fare_inr=b.fare_inr,
                dep_iso=b.departure_iso,
                from_hub=b.origin_hub,
            )
            viable.append(item)

    safe_options = [
        v for v in viable if v["recommended_safety"] in ("SAFE_POST_P90", "DIRECT_ORIGIN", "CATCHABLE_FOG_DELAYED")
    ]
    pool = safe_options if safe_options else viable

    immediate_pool = [
        v for v in pool if v["minutes_after_p90"] <= 210 or v["recommended_safety"] == "DIRECT_ORIGIN"
    ]
    scarcity_pool = immediate_pool if immediate_pool else pool

    total_seats = sum(v["seats_left"] for v in scarcity_pool)
    total_burn = round(sum(v["burn_rate_per_hr"] for v in scarcity_pool), 2)
    tts_min = int(round((total_seats / total_burn) * 60)) if total_burn > 0 and total_seats > 0 else None

    viable.sort(
        key=lambda x: (
            0 if x["recommended_safety"] != "RISKY_POST_P50" else 1,
            x["fare_inr"],
            x["departure_iso"],
        )
    )
    return {
        "viable_backups": viable,
        "total_viable_seats": total_seats,
        "burn_rate_per_hr": total_burn,
        "time_to_sellout_min": tts_min,
    }


def evaluate_trip(
    trip_id: str,
    train: TrainTelemetry,
    leg2: Leg2Info,
    probes: list[CorridorProbe],
    backups: list[BackupOption],
    mobility_profile: str = "standard_luggage",
    now: datetime | None = None,
    previous_state: PhysicalState | None = None,
    recovery_streak: int = 0,
) -> TripEvaluation:
    ref = (now or datetime.now(IST)).astimezone(IST)
    eta_info = compute_implied_delay_and_eta(train, probes, ref)

    xfer = compute_transfer_window(
        interchange_station=train.interchange_station,
        leg2_type=leg2.leg2_type,
        departure_station=leg2.departure_station,
        assigned_platform=leg2.assigned_platform,
        arrival_clock_ist=eta_info["eta_p50"],
        mobility_profile=mobility_profile,
        leg1_platform=train.assigned_platform,
        leg1_delay_min=eta_info["implied_min_delay_min"],
        probe_drag_min=eta_info["probe_drag_min"],
        crowd_level=getattr(train, "crowd_level", "normal"),
    )

    leg2_sched = parse_iso(leg2.scheduled_dep_iso)
    leg2_etd_expected = leg2_sched + timedelta(minutes=leg2.live_delay_min)
    leg2_etd_low = max(
        leg2_sched,
        leg2_sched + timedelta(minutes=max(0, leg2.live_delay_min - leg2.recoverable_slack_min)),
    )

    margin_best = int((leg2_etd_expected - (eta_info["eta_p10"] + timedelta(minutes=xfer["p10_min"]))).total_seconds() // 60)
    margin_expected = int((leg2_etd_expected - (eta_info["eta_p50"] + timedelta(minutes=xfer["p50_min"]))).total_seconds() // 60)
    margin_worst = int((leg2_etd_low - (eta_info["eta_p90"] + timedelta(minutes=xfer["p90_min"]))).total_seconds() // 60)

    miss_prob = compute_miss_probability(margin_best, margin_expected, margin_worst)

    if miss_prob >= 0.95 or margin_best <= 0:
        raw_state: PhysicalState = "BROKEN"
    elif eta_info["is_stale"] and miss_prob >= 0.50:
        raw_state = "AT_RISK_UNCERTAIN"
    elif miss_prob >= 0.22:
        raw_state = "TIGHT"
    else:
        raw_state = "SAFE"

    physical_state: PhysicalState = raw_state
    if previous_state in ("TIGHT", "AT_RISK_UNCERTAIN") and raw_state == "SAFE":
        if margin_worst < 15 and recovery_streak < 2:
            physical_state = "TIGHT"

    refund_info = evaluate_refund_cliffs(leg2, ref)
    backup_info = evaluate_backups(
        backups=backups,
        eta_p50=eta_info["eta_p50"],
        eta_p90=eta_info["eta_p90"],
        xfer_min=xfer["min_min"],
        xfer_max=xfer["max_min"],
        interchange_station=train.interchange_station,
        mobility_profile=mobility_profile,
        leg1_platform=train.assigned_platform,
        leg1_delay_min=eta_info["implied_min_delay_min"],
        probe_drag_min=eta_info["probe_drag_min"],
        crowd_level=getattr(train, "crowd_level", "normal"),
    )

    # Pre-boarding >3h TDR check
    boarding_sched = parse_iso(train.boarding_sched_iso)
    not_yet_boarded = (not train.boarded) and (
        ref < boarding_sched + timedelta(minutes=eta_info["implied_min_delay_min"])
    )

    # Causal Expected-Regret Calculus (drives alert timing under patchy updates!)
    cancel_forfeit = max(0, leg2.ticket_fare_inr - refund_info["recoverable_refund_inr"])
    false_alarm_cost = (
        0
        if (leg2.pnr_linked and leg2.leg2_type == "train")
        else int(round((1.0 - miss_prob) * max(120 if not refund_info["is_sunk_cost"] else 0, cancel_forfeit)))
    )
    future_tiers = refund_info.get("future_tiers") or []
    if len(future_tiers) >= 2:
        next_tier_drop = max(0, future_tiers[0][1].refund_inr - future_tiers[1][1].refund_inr)
    elif len(future_tiers) == 1:
        next_tier_drop = max(0, future_tiers[0][1].refund_inr)
    else:
        next_tier_drop = 0

    tts = backup_info["time_to_sellout_min"]
    scarcity_surcharge = 450 if (tts is not None and tts <= 45) or (0 < backup_info["total_viable_seats"] <= 4) else 0
    sunk_exposure = (
        0
        if (refund_info["is_sunk_cost"] or (leg2.pnr_linked and leg2.leg2_type == "train"))
        else int(round(leg2.ticket_fare_inr * 0.35))
    )
    waiting_regret = int(round(miss_prob * (next_tier_drop + scarcity_surcharge + sunk_exposure)))
    regret_favors_act = waiting_regret > false_alarm_cost

    # Next optimal EventBridge Scheduler wake-up timestamp (before cliff / PF lock / sellout)
    check_candidates: list[datetime] = []
    if refund_info["next_cutoff_iso"] and not refund_info["is_sunk_cost"]:
        cliff_wake = parse_iso(refund_info["next_cutoff_iso"]) - timedelta(minutes=25)
        if cliff_wake > ref + timedelta(minutes=1):
            check_candidates.append(cliff_wake)
    if train.assigned_platform is None:
        pf_wake = eta_info["eta_p50"] - timedelta(minutes=35)
        if pf_wake > ref + timedelta(minutes=2):
            check_candidates.append(pf_wake)
    if eta_info["is_stale"] and physical_state in ("TIGHT", "AT_RISK_UNCERTAIN"):
        check_candidates.append(ref + timedelta(minutes=20))
    if tts is not None and tts <= 90:
        check_candidates.append(ref + timedelta(minutes=max(5, tts // 2)))
    next_decision_check_iso = min(check_candidates).isoformat() if check_candidates else None

    # Decision Rule combining physical feasibility + causal expected regret
    action: ActionRecommendation
    headline: str
    explanation: list[str] = []

    if not_yet_boarded and eta_info["implied_min_delay_min"] >= 180:
        action = "PREBOARD_TDR_RESCUE"
        headline = f"Don't board {train.train_no} — file IRCTC TDR before departure for 100% refund"
        explanation.append(
            f"Leg 1 is already +{eta_info['implied_min_delay_min']}m late (>3h threshold) before reaching {train.boarding_station}."
        )
        explanation.append(
            "Under Indian Railways rules, filing TDR before actual departure gives a full refund with zero clerkage."
        )
    elif physical_state == "BROKEN":
        action = "RECOVER_NOW"
        headline = f"Connection BROKEN — book safe post-{eta_info['eta_p90'].strftime('%H:%M')} backup now"
        explanation.append(
            f"Even optimistic arrival ({eta_info['eta_p10'].strftime('%H:%M')}) + min transfer ({xfer['min_min']}m) misses {leg2.service_id} ({leg2_etd_expected.strftime('%H:%M')})."
        )
    elif (
        not refund_info["is_sunk_cost"]
        and not (leg2.pnr_linked and leg2.leg2_type == "train")
        and refund_info["recoverable_refund_inr"] >= 250
        and refund_info["minutes_to_cutoff"] is not None
        and refund_info["minutes_to_cutoff"] <= 35
        and miss_prob >= 0.50
        and regret_favors_act
    ):
        action = "ACT_BEFORE_CUTOFF"
        headline = (
            f"Cancel {leg2.service_id} within {refund_info['minutes_to_cutoff']}m to save "
            f"Rs.{refund_info['recoverable_refund_inr']} before cutoff"
        )
        explanation.append(
            f"Miss probability is {int(miss_prob * 100)}% while waiting past {parse_iso(refund_info['next_cutoff_iso']).strftime('%H:%M')} forfeits Rs.{refund_info['recoverable_refund_inr']} (Wait regret Rs.{waiting_regret} > False-alarm risk Rs.{false_alarm_cost})."
        )
    elif (
        miss_prob >= 0.45
        and (
            (0 < backup_info["total_viable_seats"] <= 4)
            or (tts is not None and tts <= 45)
        )
        and (regret_favors_act or backup_info["total_viable_seats"] <= 2)
    ):
        action = "ACT_SCARCITY"
        headline = (
            f"Backup seats selling out ({backup_info['total_viable_seats']} left across corridor"
            + (f", ~{tts}m to sellout" if tts is not None else "")
            + ") — switch now"
        )
        explanation.append(
            f"Aggregate corridor burn rate is {backup_info['burn_rate_per_hr']} seats/hr due to delayed-train demand shock (Wait regret Rs.{waiting_regret} > False-alarm Rs.{false_alarm_cost})."
        )
    elif physical_state in ("TIGHT", "AT_RISK_UNCERTAIN") or miss_prob >= 0.45:
        action = "WATCH_CLOSELY"
        if leg2.pnr_linked and leg2.leg2_type == "train":
            headline = f"TIGHT ({int(miss_prob * 100)}% risk) — WAIT! Linked PNR protects your Leg 2 refund"
            explanation.append(
                f"Leg 2 ({leg2.service_id}) is protected by IRCTC Linked PNR (100% 3h post-arrival TDR) and running +{leg2.live_delay_min}m late."
            )
        elif refund_info["is_sunk_cost"]:
            headline = f"TIGHT ({int(miss_prob * 100)}% risk) — HOLD! Leg 2 refund already sunk; wait for certainty"
            explanation.append(
                "Leg 2 cancellation cliff has already passed (Rs.0 recoverable), so cancelling early saves nothing."
            )
        else:
            headline = (
                f"TIGHT ({int(miss_prob * 100)}% risk) — DO NOT panic-book yet "
                f"({backup_info['total_viable_seats']} safe seats available)"
            )
            explanation.append(
                f"Holding alert to prevent Rs.{false_alarm_cost} false-alarm cancellation loss while {backup_info['total_viable_seats']} safe backup seats remain."
            )
        if leg2.live_delay_min >= 20:
            explanation.append(
                f"Two-sided tracking: Leg 2 ({leg2.service_id}) is also delayed +{leg2.live_delay_min}m, preserving {margin_expected}m expected margin."
            )
    else:
        action = "WAIT"
        headline = f"Connection SAFE ({int(miss_prob * 100)}% miss risk) — stay on plan"
        explanation.append(
            f"Expected margin is +{margin_expected}m (worst-case +{margin_worst}m) including {xfer['regime']}."
        )

    if eta_info["is_stale"]:
        explanation.append(
            f"Stale feed override: API says +{train.reported_delay_min}m ({eta_info['staleness_min']}m old), "
            f"dead-reckoning proves >= +{eta_info['implied_min_delay_min']}m."
        )
    if eta_info["probe_drag_min"] > 0:
        explanation.append(
            f"Corridor probe radar ({train.corridor_segment}): ahead trains show +{eta_info['probe_drag_min']}m fog drag."
        )

    intercept_hint = None
    if miss_prob >= 0.40:
        intercept_hint = EARLIER_INTERCEPT_HINTS.get((train.interchange_station, leg2.departure_station))
        if not intercept_hint:
            try:
                from .catalog import find_early_intercept_hint

                intercept_hint = find_early_intercept_hint(
                    train.train_no,
                    train.boarding_station,
                    train.interchange_station,
                    leg2.departure_station,
                )
            except Exception:
                intercept_hint = None

    top_backup = backup_info["viable_backups"][0] if backup_info["viable_backups"] else None
    backup_str = (
        f"Next safe: {top_backup['service_id']} {parse_iso(top_backup['effective_departure_iso']).strftime('%H:%M')} "
        f"({top_backup['seats_left']} seats, Rs.{top_backup['fare_inr']})."
        if top_backup
        else "Check station counters for CURR_AVBL."
    )
    cutoff_str = (
        f" Cancel {leg2.service_id} in {refund_info['minutes_to_cutoff']}m to save Rs.{refund_info['recoverable_refund_inr']}."
        if (not refund_info["is_sunk_cost"] and refund_info["minutes_to_cutoff"] and refund_info["minutes_to_cutoff"] <= 60)
        else ""
    )
    sms_payload = (
        f"FOG MODE [{action}]: {train.train_no} implied +{eta_info['implied_min_delay_min']}m "
        f"(stale {eta_info['staleness_min']}m). {int(miss_prob * 100)}% miss risk vs {leg2.service_id}.{cutoff_str} {backup_str}"
    )[:318]

    ev_wait_vs_act = {
        "act_now_regret_inr": false_alarm_cost,
        "wait_regret_inr": waiting_regret,
        "net_advantage_alert_now_inr": waiting_regret - false_alarm_cost,
        "uncertainty_min": eta_info["uncertainty_min"],
        "recommended_timing": (
            "ALERT_AND_ACT_NOW"
            if action in ("ACT_BEFORE_CUTOFF", "ACT_SCARCITY", "RECOVER_NOW", "PREBOARD_TDR_RESCUE")
            else "HOLD_SILENTLY"
        ),
    }

    if action in ("ACT_BEFORE_CUTOFF", "ACT_SCARCITY", "RECOVER_NOW", "PREBOARD_TDR_RESCUE"):
        alert_channel = "URGENT_SNS"
        alert_worthy = True
    elif action == "WATCH_CLOSELY":
        alert_channel = "IN_APP"
        alert_worthy = False
    else:
        alert_channel = "SILENT"
        alert_worthy = False

    if action == "PREBOARD_TDR_RESCUE":
        alert_rationale = f"Urgent SNS alert: Train is already +{eta_info['implied_min_delay_min']}m late before boarding; filing TDR now recovers 100% fare."
    elif action == "RECOVER_NOW":
        alert_rationale = f"Urgent SNS alert: Even P10 optimistic arrival ({eta_info['eta_p10'].strftime('%H:%M')}) + {xfer['p10_min']}m transfer misses {leg2.service_id}."
    elif action == "ACT_BEFORE_CUTOFF":
        alert_rationale = f"Urgent SNS alert: Waiting past {parse_iso(refund_info['next_cutoff_iso']).strftime('%H:%M')} forfeits Rs.{refund_info['recoverable_refund_inr']} despite {eta_info['staleness_min']}m feed gap."
    elif action == "ACT_SCARCITY":
        alert_rationale = f"Urgent SNS alert: Only {backup_info['total_viable_seats']} safe seats left (~{tts}m to sellout); waiting destroys backup options."
    elif action == "WATCH_CLOSELY":
        if leg2.pnr_linked and leg2.leg2_type == "train":
            alert_rationale = "Alert held (in-app only): Updates are uncertain, but Linked PNR protects your Leg 2 refund—no need to panic-cancel."
        elif refund_info["is_sunk_cost"]:
            alert_rationale = "Alert held (in-app only): Refund cutoff already passed (Rs.0 at stake), so waiting for certainty has zero financial downside."
        else:
            alert_rationale = f"Alert held (in-app only): {backup_info['total_viable_seats']} safe seats remain and waiting avoids Rs.{false_alarm_cost} false-alarm loss."
    else:
        alert_rationale = f"Silent watch: +{margin_expected}m expected margin clears worst-case transfer ({xfer['p90_min']}m)."

    return TripEvaluation(
        trip_id=trip_id,
        evaluated_at_iso=ref.isoformat(),
        physical_state=physical_state,
        raw_physical_state=raw_state,
        action=action,
        alert_channel=alert_channel,
        alert_rationale=alert_rationale,
        miss_probability=miss_prob,
        staleness_min=eta_info["staleness_min"],
        is_stale=eta_info["is_stale"],
        reported_delay_min=train.reported_delay_min,
        implied_min_delay_min=eta_info["implied_min_delay_min"],
        probe_drag_min=eta_info["probe_drag_min"],
        uncertainty_min=eta_info["uncertainty_min"],
        eta_p10_iso=eta_info["eta_p10"].isoformat(),
        eta_p50_iso=eta_info["eta_p50"].isoformat(),
        eta_p90_iso=eta_info["eta_p90"].isoformat(),
        leg2_etd_iso=leg2_etd_expected.isoformat(),
        transfer_min_min=xfer["min_min"],
        transfer_max_min=xfer["max_min"],
        transfer_p10_min=xfer["p10_min"],
        transfer_p50_min=xfer["p50_min"],
        transfer_p90_min=xfer["p90_min"],
        platform_reassignment_risk=xfer["platform_reassignment_risk"],
        transfer_regime=xfer["regime"],
        transfer_breakdown=xfer["breakdown"],
        margin_best_min=margin_best,
        margin_expected_min=margin_expected,
        margin_worst_min=margin_worst,
        recoverable_refund_inr=refund_info["recoverable_refund_inr"],
        next_cutoff_iso=refund_info["next_cutoff_iso"],
        next_cutoff_label=refund_info["next_cutoff_label"],
        minutes_to_cutoff=refund_info["minutes_to_cutoff"],
        is_sunk_cost=refund_info["is_sunk_cost"],
        ev_wait_vs_act=ev_wait_vs_act,
        total_viable_seats=backup_info["total_viable_seats"],
        seat_burn_rate_per_hr=backup_info["burn_rate_per_hr"],
        time_to_sellout_min=backup_info["time_to_sellout_min"],
        earlier_intercept_hint=intercept_hint,
        headline=headline,
        explanation=explanation,
        sms_payload=sms_payload,
        viable_backups=backup_info["viable_backups"],
        alert_worthy=alert_worthy,
        next_decision_check_iso=next_decision_check_iso,
    )
