from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.loot import LootDraw, LootPartyStats

LootScope = Literal["official", "test"]
LootModeFilter = Literal["all", "classic", "weighted"]


class LootVoidRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=1, max_length=300)

    @field_validator("reason")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("A reason is required")
        return value.strip()


class LootVoid(BaseModel):
    at: datetime
    by: str
    reason: str


class LootRecord(BaseModel):
    draw: LootDraw
    saved_at: datetime
    saved_by: str
    voided: LootVoid | None = None


class LootHistoryRow(BaseModel):
    id: UUID
    mode: Literal["classic", "weighted"]
    saved_at: datetime
    participants: int
    lots: int
    winners: list[str]
    voided: bool


class LootHistory(BaseModel):
    records: list[LootHistoryRow]
    parties: list[LootPartyStats]
    total: int
    counted: int
    voided: int
    lots: int
    offset: int
    limit: int
