from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from typing import Any, Literal

PhysicalState = Literal["SAFE", "TIGHT", "AT_RISK_UNCERTAIN", "BROKEN"]
ActionRecommendation = Literal[
    "WAIT",
    "WATCH_CLOSELY",
    "ACT_BEFORE_CUTOFF",
    "ACT_SCARCITY",
    "RECOVER_NOW",
    "PREBOARD_TDR_RESCUE",
]
MobilityProfile = Literal["solo_light", "standard_luggage", "family_elders"]
Leg2Type = Literal["train", "bus"]
TicketStatus = Literal["CNF", "RAC", "WL", "BUS_FLEX", "BUS_NONREF"]
TrainPriority = Literal["PREMIUM", "EXPRESS"]


AlertChannel = Literal["SILENT", "IN_APP", "URGENT_SNS"]
CrowdLevel = Literal["normal", "heavy"]


@dataclass
class TrainTelemetry:
    train_no: str
    train_name: str
    run_date: str
    corridor_segment: str
    priority_tier: TrainPriority
    origin_station: str
    interchange_station: str
    boarding_station: str
    boarding_sched_iso: str
    scheduled_arrival_iso: str
    last_station_code: str
    next_station_code: str
    next_station_sched_iso: str
    reported_delay_min: int
    last_api_update_iso: str
    remaining_distance_km: int
    remaining_slack_min: int
    assigned_platform: int | None = None
    boarded: bool = True
    polled_heartbeat_iso: str | None = None
    last_station_sched_iso: str | None = None
    crowd_level: CrowdLevel = "normal"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TrainTelemetry:
        allowed = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in allowed})


@dataclass
class CorridorProbe:
    segment: str
    probe_train_no: str
    observed_added_delay_min: int
    recorded_at_iso: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CorridorProbe:
        allowed = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in allowed})


@dataclass
class RefundTier:
    cutoff_iso: str
    refund_inr: int
    label: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Leg2Info:
    leg2_type: Leg2Type
    service_id: str
    service_name: str
    departure_station: str
    destination_city: str
    scheduled_dep_iso: str
    live_delay_min: int
    recoverable_slack_min: int
    ticket_fare_inr: int
    ticket_status: TicketStatus
    pnr_linked: bool
    assigned_platform: int | None = None
    refund_tiers: list[RefundTier] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Leg2Info:
        allowed = {f.name for f in fields(cls)}
        clean = {k: v for k, v in data.items() if k in allowed and k != "refund_tiers"}
        tiers = [RefundTier(**r) for r in data.get("refund_tiers", [])]
        return cls(**clean, refund_tiers=tiers)


@dataclass
class BackupOption:
    service_id: str
    mode: Leg2Type
    service_name: str
    origin_hub: str
    dest_city: str
    departure_iso: str
    fare_inr: int
    seats_left: int
    burn_rate_per_hr: float
    availability_tag: str  # e.g., CURR_AVBL, CNF, RAC, VOLVO_AC
    transfer_from_interchange: str
    recommended_safety: str = "SAFE_POST_P90"
    live_delay_min: int = 0
    effective_departure_iso: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BackupOption:
        allowed = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in allowed})


@dataclass
class TripEvaluation:
    trip_id: str
    evaluated_at_iso: str
    physical_state: PhysicalState
    raw_physical_state: PhysicalState
    action: ActionRecommendation
    alert_channel: AlertChannel
    alert_rationale: str
    miss_probability: float
    staleness_min: int
    is_stale: bool
    reported_delay_min: int
    implied_min_delay_min: int
    probe_drag_min: int
    uncertainty_min: int
    eta_p10_iso: str
    eta_p50_iso: str
    eta_p90_iso: str
    leg2_etd_iso: str
    transfer_min_min: int
    transfer_max_min: int
    transfer_p10_min: int
    transfer_p50_min: int
    transfer_p90_min: int
    platform_reassignment_risk: bool
    transfer_regime: str
    transfer_breakdown: dict[str, Any]
    margin_best_min: int
    margin_expected_min: int
    margin_worst_min: int
    recoverable_refund_inr: int
    next_cutoff_iso: str | None
    next_cutoff_label: str | None
    minutes_to_cutoff: int | None
    is_sunk_cost: bool
    ev_wait_vs_act: dict[str, Any]
    total_viable_seats: int
    seat_burn_rate_per_hr: float
    time_to_sellout_min: int | None
    earlier_intercept_hint: str | None
    headline: str
    explanation: list[str]
    sms_payload: str
    viable_backups: list[dict[str, Any]]
    alert_worthy: bool
    next_decision_check_iso: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
