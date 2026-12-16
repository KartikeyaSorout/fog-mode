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
    Compute wall-clock dead-reckoning lower bound, upstream corridor probe drag,
    and asymmetric [P10, P50, P90] arrival timestamps.
    """
    last_upd = parse_iso(train.last_api_update_iso)
    staleness_min = max(0, int((now - last_upd).total_seconds() // 60))

    next_sched = parse_iso(train.next_station_sched_iso)
    wall_clock_overdue = 0
    if now > next_sched:
        wall_clock_overdue = int((now - next_sched).total_seconds() // 60)

    implied_min_delay = max(train.reported_delay_min, wall_clock_overdue)

    # Probe-train corridor radar (recent 2 hours on same segment)
    recent_probes = [
        p
        for p in probes
        if p.segment == train.corridor_segment
        and (now - parse_iso(p.recorded_at_iso)).total_seconds() <= 7200
    ]
    if recent_probes:
        drags = sorted(p.observed_added_delay_min for p in recent_probes)
        avg_probe = sum(drags) / len(drags)
        p90_probe = drags[min(len(drags) - 1, int(0.85 * len(drags)))]
    else:
        avg_probe = 0.0
        p90_probe = 0.0

    tier_weight = 0.65 if train.priority_tier == "PREMIUM" else 1.0
    # Corridor drag matters most when train is still >40km out or feed is stale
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
    # Staleness adds epistemic uncertainty to median & upper tail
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
        "eta_p10": sched_arr + timedelta(minutes=p10_delay),
        "eta_p50": sched_arr + timedelta(minutes=p50_delay),
        "eta_p90": sched_arr + timedelta(minutes=p90_delay),
    }


def compute_transfer_window(
    interchange_station: str,
    leg2: Leg2Info,
    arrival_clock_ist: datetime,
    mobility_profile: str,
    leg1_platform: int | None,
) -> dict[str, Any]:
    """
    Context-aware dynamic transfer model:
    - Same-station platform FOB range vs exact platform pair
    - Inter-station Metro day window vs late-night fog cab regime
    - Mobility multiplier + operator boarding cutoff buffer
    """
    mult = MOBILITY_MULTIPLIERS.get(mobility_profile, 1.2)
    deboard_min = 4 if mobility_profile == "solo_light" else 6
    boarding_cutoff = 10 if leg2.leg2_type == "train" else 15

    same_station = leg2.departure_station == interchange_station
    if same_station:
        default_stn = {
            "name": interchange_station,
            "platforms": 6,
            "same_pf_walk_min": 6,
            "cross_fob_walk_min": 14,
            "unknown_pf_range": (6, 15),
        }
        stn = STATION_META.get(interchange_station, default_stn)
        if leg1_platform is not None and leg2.assigned_platform is not None:
            pf_diff = abs(leg1_platform - leg2.assigned_platform)
            if pf_diff <= 1:
                walk_min, walk_max = stn["same_pf_walk_min"], stn["same_pf_walk_min"] + 3
                regime = f"Adjacent Platform (PF {leg1_platform} -> PF {leg2.assigned_platform})"
            else:
                scaled = int(
                    round(
                        stn["same_pf_walk_min"]
                        + (pf_diff / max(1, stn["platforms"] - 1))
                        * (stn["cross_fob_walk_min"] - stn["same_pf_walk_min"])
                    )
                )
                walk_min, walk_max = max(7, scaled - 2), scaled + 5
                regime = f"Cross-FOB Walk (PF {leg1_platform} -> PF {leg2.assigned_platform})"
        else:
            walk_min, walk_max = stn["unknown_pf_range"]
            regime = f"Same-Station FOB Range (PF TBD at {interchange_station})"
    else:
        link = INTERSTATION_LINKS.get((interchange_station, leg2.departure_station))
        clock_min = arrival_clock_ist.hour * 60 + arrival_clock_ist.minute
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
                    leg2.departure_station,
                    arrival_clock_ist,
                )
            except Exception:
                is_night = clock_min >= 23 * 60 or clock_min < 5 * 60 + 30
                walk_min, walk_max = (32, 52) if is_night else (22, 34)
                regime = "Night Fog Cab/Auto" if is_night else "City Transit Transfer"

    t_min = int(round(deboard_min + walk_min * mult + boarding_cutoff))
    t_max = int(round(deboard_min + walk_max * mult + boarding_cutoff))
    return {
        "min_min": t_min,
        "max_min": max(t_min + 2, t_max),
        "regime": regime,
        "breakdown": {
            "deboard_min": deboard_min,
            "transit_raw_range": [walk_min, walk_max],
            "mobility_multiplier": mult,
            "boarding_buffer_min": boarding_cutoff,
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
        # Worst case still makes it (0 to 20 min buffer)
        return round(0.03 + 0.19 * (1.0 - margin_worst / 20.0), 3)
    if margin_mid >= 0:
        # Median makes it, pessimistic misses -> Tight / Amber zone (22%..55%)
        span = max(1, margin_mid - margin_worst)
        frac = (0 - margin_worst) / span
        return round(min(0.56, 0.22 + 0.34 * frac), 3)
    # Median already misses, optimistic still makes it -> High risk (56%..95%)
    span = max(1, margin_best - margin_mid)
    frac = (0 - margin_mid) / span
    return round(min(0.95, 0.56 + 0.39 * frac), 3)


def evaluate_refund_cliffs(leg2: Leg2Info, now: datetime) -> dict[str, Any]:
    """Determine recoverable refund now and time until next financial cliff."""
    if leg2.pnr_linked and leg2.leg2_type == "train":
        return {
            "recoverable_refund_inr": leg2.ticket_fare_inr,
            "next_cutoff_iso": leg2.scheduled_dep_iso,
            "next_cutoff_label": "IRCTC Linked PNR (100% 3h Post-Arrival TDR)",
            "minutes_to_cutoff": None,
            "is_sunk_cost": False,
        }

    future_tiers: list[tuple[datetime, RefundTier]] = []
    for tier in leg2.refund_tiers:
        dt = parse_iso(tier.cutoff_iso)
        if dt > now:
            future_tiers.append((dt, tier))
    future_tiers.sort(key=lambda x: x[0])

    if not future_tiers:
        # Waitlisted train tickets auto-refund after charting; non-refundable/past-cliff are sunk
        if leg2.ticket_status == "WL":
            return {
                "recoverable_refund_inr": leg2.ticket_fare_inr,
                "next_cutoff_iso": None,
                "next_cutoff_label": "WL Auto-Refund on Charting",
                "minutes_to_cutoff": None,
                "is_sunk_cost": False,
            }
        return {
            "recoverable_refund_inr": 0,
            "next_cutoff_iso": None,
            "next_cutoff_label": "Refund Cutoff Passed (Sunk Cost)",
            "minutes_to_cutoff": None,
            "is_sunk_cost": True,
        }

    next_dt, next_tier = future_tiers[0]
    mins_left = max(1, int((next_dt - now).total_seconds() // 60))
    return {
        "recoverable_refund_inr": next_tier.refund_inr,
        "next_cutoff_iso": next_tier.cutoff_iso,
        "next_cutoff_label": next_tier.label,
        "minutes_to_cutoff": mins_left,
        "is_sunk_cost": next_tier.refund_inr <= 0,
    }


def evaluate_backups(
    backups: list[BackupOption],
    eta_p50: datetime,
    eta_p90: datetime,
    xfer_min: int,
    xfer_max: int,
) -> dict[str, Any]:
    """
    Filter backups so users do NOT book a backup they will also miss.
    Compute aggregate seats & burn-rate across a 3-hour viable recovery window.
    """
    safe_cutoff = eta_p90 + timedelta(minutes=xfer_max)
    risky_cutoff = eta_p50 + timedelta(minutes=xfer_min)
    window_end = safe_cutoff + timedelta(hours=5)

    viable: list[dict[str, Any]] = []
    for b in backups:
        if b.seats_left <= 0:
            continue
        dep = parse_iso(b.departure_iso)
        # Direct origin bypasses interchange completely!
        is_direct = b.availability_tag == "DIRECT_ORIGIN"
        if is_direct or (dep >= safe_cutoff and dep <= window_end):
            item = b.to_dict()
            item["recommended_safety"] = "DIRECT_ORIGIN" if is_direct else "SAFE_POST_P90"
            item["minutes_after_p90"] = int((dep - safe_cutoff).total_seconds() // 60)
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
            item["minutes_after_p90"] = int((dep - safe_cutoff).total_seconds() // 60)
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

    safe_options = [v for v in viable if v["recommended_safety"] in ("SAFE_POST_P90", "DIRECT_ORIGIN")]
    pool = safe_options if safe_options else viable

    # Aggregate scarcity in the immediate 3.5-hour window after safe cutoff
    immediate_pool = [
        v for v in pool if v["minutes_after_p90"] <= 210 or v["recommended_safety"] == "DIRECT_ORIGIN"
    ]
    scarcity_pool = immediate_pool if immediate_pool else pool

    total_seats = sum(v["seats_left"] for v in scarcity_pool)
    total_burn = round(sum(v["burn_rate_per_hr"] for v in scarcity_pool), 2)
    tts_min = int(round((total_seats / total_burn) * 60)) if total_burn > 0 and total_seats > 0 else None

    viable.sort(key=lambda x: (0 if x["recommended_safety"] != "RISKY_POST_P50" else 1, x["fare_inr"], x["departure_iso"]))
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
        leg2=leg2,
        arrival_clock_ist=eta_info["eta_p50"],
        mobility_profile=mobility_profile,
        leg1_platform=train.assigned_platform,
    )

    # Two-sided Leg 2 ETD
    leg2_sched = parse_iso(leg2.scheduled_dep_iso)
    leg2_etd_expected = leg2_sched + timedelta(minutes=leg2.live_delay_min)
    leg2_etd_low = max(
        leg2_sched,
        leg2_sched + timedelta(minutes=max(0, leg2.live_delay_min - leg2.recoverable_slack_min)),
    )

    margin_best = int((leg2_etd_expected - (eta_info["eta_p10"] + timedelta(minutes=xfer["min_min"]))).total_seconds() // 60)
    margin_expected = int((leg2_etd_expected - (eta_info["eta_p50"] + timedelta(minutes=(xfer["min_min"] + xfer["max_min"]) // 2))).total_seconds() // 60)
    margin_worst = int((leg2_etd_low - (eta_info["eta_p90"] + timedelta(minutes=xfer["max_min"]))).total_seconds() // 60)

    miss_prob = compute_miss_probability(margin_best, margin_expected, margin_worst)

    # Physical State with hysteresis protection
    if miss_prob >= 0.95 or margin_best <= 0:
        raw_state: PhysicalState = "BROKEN"
    elif eta_info["is_stale"] and miss_prob >= 0.50:
        raw_state = "AT_RISK_UNCERTAIN"
    elif miss_prob >= 0.22:
        raw_state = "TIGHT"
    else:
        raw_state = "SAFE"

    # Hysteresis: require sustained improvement before clearing TIGHT -> SAFE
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
    )

    # Pre-boarding >3h TDR check
    boarding_sched = parse_iso(train.boarding_sched_iso)
    not_yet_boarded = (not train.boarded) and (
        ref < boarding_sched + timedelta(minutes=eta_info["implied_min_delay_min"])
    )

    # Action Decision Engine (Expected-Regret Calculus)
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
        and refund_info["recoverable_refund_inr"] >= 300
        and refund_info["minutes_to_cutoff"] is not None
        and refund_info["minutes_to_cutoff"] <= 30
        and miss_prob >= 0.55
    ):
        action = "ACT_BEFORE_CUTOFF"
        headline = (
            f"Cancel {leg2.service_id} within {refund_info['minutes_to_cutoff']}m to save "
            f"Rs.{refund_info['recoverable_refund_inr']} before cutoff"
        )
        explanation.append(
            f"Miss probability is {int(miss_prob * 100)}% while feed is {eta_info['staleness_min']}m stale (implied +{eta_info['implied_min_delay_min']}m)."
        )
        explanation.append(
            f"Waiting past {parse_iso(refund_info['next_cutoff_iso']).strftime('%H:%M')} forfeits Rs.{refund_info['recoverable_refund_inr']}."
        )
    elif (
        miss_prob >= 0.45
        and (
            (backup_info["total_viable_seats"] > 0 and backup_info["total_viable_seats"] <= 4)
            or (
                backup_info["time_to_sellout_min"] is not None
                and backup_info["time_to_sellout_min"] <= 45
            )
        )
    ):
        action = "ACT_SCARCITY"
        tts = backup_info["time_to_sellout_min"]
        headline = (
            f"Backup seats selling out ({backup_info['total_viable_seats']} left across corridor"
            + (f", ~{tts}m to sellout" if tts is not None else "")
            + ") — switch now"
        )
        explanation.append(
            f"Aggregate corridor burn rate is {backup_info['burn_rate_per_hr']} seats/hr due to delayed-train demand shock."
        )
    elif physical_state in ("TIGHT", "AT_RISK_UNCERTAIN"):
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
    if miss_prob >= 0.45:
        intercept_hint = EARLIER_INTERCEPT_HINTS.get((train.interchange_station, leg2.departure_station))

    # Build <320 char offline-readable 2G SMS payload
    top_backup = backup_info["viable_backups"][0] if backup_info["viable_backups"] else None
    backup_str = (
        f"Next safe: {top_backup['service_id']} {parse_iso(top_backup['departure_iso']).strftime('%H:%M')} "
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

    alert_worthy = action in (
        "ACT_BEFORE_CUTOFF",
        "ACT_SCARCITY",
        "RECOVER_NOW",
        "PREBOARD_TDR_RESCUE",
        "WATCH_CLOSELY",
    )

    return TripEvaluation(
        trip_id=trip_id,
        evaluated_at_iso=ref.isoformat(),
        physical_state=physical_state,
        action=action,
        miss_probability=miss_prob,
        staleness_min=eta_info["staleness_min"],
        is_stale=eta_info["is_stale"],
        reported_delay_min=train.reported_delay_min,
        implied_min_delay_min=eta_info["implied_min_delay_min"],
        probe_drag_min=eta_info["probe_drag_min"],
        eta_p10_iso=eta_info["eta_p10"].isoformat(),
        eta_p50_iso=eta_info["eta_p50"].isoformat(),
        eta_p90_iso=eta_info["eta_p90"].isoformat(),
        leg2_etd_iso=leg2_etd_expected.isoformat(),
        transfer_min_min=xfer["min_min"],
        transfer_max_min=xfer["max_min"],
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
        total_viable_seats=backup_info["total_viable_seats"],
        seat_burn_rate_per_hr=backup_info["burn_rate_per_hr"],
        time_to_sellout_min=backup_info["time_to_sellout_min"],
        earlier_intercept_hint=intercept_hint,
        headline=headline,
        explanation=explanation,
        sms_payload=sms_payload,
        viable_backups=backup_info["viable_backups"],
        alert_worthy=alert_worthy,
    )
