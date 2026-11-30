from typing import Any

from pydantic import BaseModel, Field


class EpicReceivedItem(BaseModel):
    date: str | None = None
    epic_name: str


class MemberAnalytics(BaseModel):
    name: str
    attended_events: int
    total_events: int
    attendance_pct: float
    max_streak: int
    total_points: int
    total_epics: int
    epics_received: list[EpicReceivedItem] = Field(default_factory=list)
    rank: int | None = None


class IGTimelineItem(BaseModel):
    id: str
    date: str
    action: str
    window: str
    points: int
    is_dominator: bool
    is_full_party: bool
    total_participants: int
    event_label: str
    present_members: list[str]


class EventPerformanceItem(BaseModel):
    event_label: str
    date: str
    action: str
    points: int
    is_dominator: bool
    is_above_average: bool


class PointsHistoryPoint(BaseModel):
    event_label: str
    date: str
    action: str
    accumulated_points: int
    event_points: int


class EpicHistoryItem(BaseModel):
    year: str
    title: str
    subtitle: str


class EpicsBalanceItem(BaseModel):
    name: str
    net_balance: float
    spent_on_epics: float
    all_points: float
    epics_received: list[EpicReceivedItem] = Field(default_factory=list)


class IGAnalyticsData(BaseModel):
    members: list[str] = Field(default_factory=list)
    total_events: int | None = None
    dominator_events_count: int | None = None
    dominator_pct: float | None = None
    max_full_party_streak: int | None = None
    average_event_points: float | None = None
    members_analytics: list[MemberAnalytics] = Field(default_factory=list)
    timeline: list[IGTimelineItem] = Field(default_factory=list)
    event_performance: list[EventPerformanceItem] = Field(default_factory=list)
    points_history: dict[str, list[PointsHistoryPoint]] = Field(default_factory=dict)
    epic_history: list[EpicHistoryItem] = Field(default_factory=list)
    epics_balance: list[EpicsBalanceItem] = Field(default_factory=list)
    summary: dict[str, Any] | None = None


class IGAnalyticsResponse(BaseModel):
    status: str = "success"
    data: IGAnalyticsData
