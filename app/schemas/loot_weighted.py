from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.loot_policy import LootPolicy


class WeeklyParty(BaseModel):
    name: str
    points: Decimal | None
    eligible: bool


class WeightedPreview(BaseModel):
    week_start: date
    week_end: date
    events: int
    reference_points: Decimal
    minimum_points: Decimal
    policy: LootPolicy
    parties: list[WeeklyParty]
    snapshot_id: str


class RoundChance(BaseModel):
    name: str
    chance: float = Field(ge=0, le=1)


class WeightedSnapshot(BaseModel):
    week_start: date
    week_end: date
    reference_points: Decimal
    minimum_points: Decimal
    policy: LootPolicy
    parties: list[WeeklyParty]
    rounds: list[list[RoundChance]]


class WeightedSaveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
