from typing import Any

from pydantic import BaseModel, Field


class CPRecord(BaseModel):
    id: str
    name: str
    active: bool = True


class ParetoItem(BaseModel):
    cp_name: str
    points: int
    contribution_pct: float
    cumulative_pct: float
    gb_pts_ratio: float


class ParetoSummary(BaseModel):
    total_points: int
    average_points: float
    top_cp: str
    total_cps: int


class ParetoData(BaseModel):
    pareto: list[ParetoItem]
    summary: ParetoSummary


class ParetoResponse(BaseModel):
    status: str = "success"
    data: ParetoData


class CPSnapshotItem(BaseModel):
    cp_name: str
    points: int


class TimelineData(BaseModel):
    current_snapshot: list[CPSnapshotItem]
    timeline: list[dict[str, Any]] = Field(default_factory=list)
    event_dates: list[str | None] = Field(default_factory=list)


class EpicSummary(BaseModel):
    total_farmed: int = 0
    total_shared: int = 0
    unassigned_count: int = 0
    total_value_gb: int = 0


class UnassignedLootItem(BaseModel):
    farm_date: str
    epic_name: str
    price_gb: int | None = 0


class EpicBreakdownItem(BaseModel):
    total: int
    shared: int
    unassigned: int
    unit_price_gb: int | None = 0


class EpicListItem(BaseModel):
    epic_name: str
    farm_date: str
    share_date: str
    price_gb: int | None = 0


class CPDistributionItem(BaseModel):
    cp_name: str
    total_epics: int
    total_gb: int
    last_share_date: str
    epics_count_by_type: dict[str, int]
    epics_list: list[EpicListItem]


class AllFarmedEpicItem(BaseModel):
    id: str
    farm_date: str
    epic_name: str
    is_shared: bool
    assigned_cp: str | None = None
    share_date: str | None = None
    price_gb: int | None = 0


class EpicData(BaseModel):
    summary: EpicSummary
    unassigned_loot: list[UnassignedLootItem] = Field(default_factory=list)
    epics_breakdown: dict[str, EpicBreakdownItem] = Field(default_factory=dict)
    cp_distribution: list[CPDistributionItem] = Field(default_factory=list)
    all_farmed_epics: list[AllFarmedEpicItem] = Field(default_factory=list)
    prices: dict[str, int] = Field(default_factory=dict)


class SnapshotInfo(BaseModel):
    updated_at: int
    stale: bool


class EpicBadgeCountResponse(SnapshotInfo):
    total_farmed: int


class EpicResponse(SnapshotInfo):
    status: str = "success"
    data: EpicData


class SummaryCardsData(BaseModel):
    weekly_mvp_cp: str
    peak_event_players: int
    peak_event_label: str
    weekly_avg_turnout: float
    total_events: int


class TimelineResponse(BaseModel):
    status: str = "success"
    data: TimelineData
    summary: SummaryCardsData


class SummaryCardsResponse(BaseModel):
    status: str = "success"
    data: SummaryCardsData


class AllianceDashboardData(BaseModel):
    stats: ParetoData
    timeline: TimelineData
    summary: SummaryCardsData


class AllianceDashboardResponse(SnapshotInfo):
    status: str = "success"
    data: AllianceDashboardData

