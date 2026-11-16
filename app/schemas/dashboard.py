from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class IronGatesMember(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str | None = None
    name: str | None = None
    balance: int | float = 0
    all_points: float = 0


class IronGatesMembersResponse(BaseModel):
    status: str
    data: list[dict[str, Any]] = Field(default_factory=list)
    message: str | None = None


class LastEpic(BaseModel):
    epic_name: str
    date: str


class PlayedEvent(BaseModel):
    name: str
    date: str
    points: str


class RankedPlayer(BaseModel):
    name: str
    score: int
    rank: int


class DashboardData(BaseModel):
    members_count: int = 0
    members_list: list[str] = Field(default_factory=list)
    total_cp_ap: int | float = 0
    avg_attendance: float = 0
    total_events_count: int = 0
    received_epics_count: int = 0
    last_epic: LastEpic | None = None
    last_played_event: PlayedEvent | None = None
    top_players_last_30: list[RankedPlayer] = Field(default_factory=list)
    all_events: list[PlayedEvent] = Field(default_factory=list)


class DashboardDataResponse(BaseModel):
    status: str
    data: DashboardData | dict[str, Any] = Field(default_factory=dict)
