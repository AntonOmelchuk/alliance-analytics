from datetime import UTC, date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.loot import LootDraw, LootPartyStats, ManualLootDraw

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


class ManualLootRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    draw: ManualLootDraw
    draw_date: date
    reason: str = Field(min_length=1, max_length=300)

    @field_validator("reason")
    @classmethod
    def nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("A reason is required")
        return value.strip()

    @field_validator("draw_date")
    @classmethod
    def not_future(cls, value: date) -> date:
        if value > datetime.now(UTC).date():
            raise ValueError("Draw date cannot be in the future")
        return value


class ManualLootAudit(BaseModel):
    draw_date: date
    reason: str


class LootRecord(BaseModel):
    draw: LootDraw | ManualLootDraw
    saved_at: datetime
    saved_by: str
    voided: LootVoid | None = None
    manual: ManualLootAudit | None = None

    @model_validator(mode="after")
    def validate_record(self):
        if self.manual is None:
            LootDraw.model_validate(self.draw.model_dump())
        elif self.draw.weighted is not None:
            raise ValueError("Manual draws cannot invent a probability snapshot")
        return self

    @property
    def draw_date(self) -> date:
        return self.manual.draw_date if self.manual else self.saved_at.astimezone(UTC).date()


class LootHistoryRow(BaseModel):
    id: UUID
    mode: Literal["classic", "weighted"]
    saved_at: datetime
    participants: int
    lots: int
    winners: list[str]
    voided: bool
    manual: ManualLootAudit | None = None


class LootHistory(BaseModel):
    records: list[LootHistoryRow]
    parties: list[LootPartyStats]
    total: int
    counted: int
    voided: int
    lots: int
    offset: int
    limit: int
