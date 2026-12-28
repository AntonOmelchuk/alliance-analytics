from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

PartyName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


class LootItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    count: int = Field(ge=1, le=10000, strict=True)


class LootLot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    winner: PartyName
    items: list[LootItem] = Field(default_factory=list, max_length=100)
    description: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def validate_contents(self):
        if not self.items and not self.description.strip():
            raise ValueError("Empty lot")
        return self


class LootDraw(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    mode: Literal["classic"]
    participants: list[PartyName] = Field(min_length=1, max_length=200)
    lots: list[LootLot] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_draw(self):
        if self.id.version != 4:
            raise ValueError("Draw ID must be a UUIDv4")
        keys = {name.lower() for name in self.participants}
        if len(keys) != len(self.participants):
            raise ValueError("Duplicate participants")
        pool = set(keys)
        for lot in self.lots:
            if not pool:
                pool = set(keys)
            if lot.winner.lower() not in pool:
                raise ValueError("Winner was not eligible in this round")
            pool.remove(lot.winner.lower())
        return self


class LootPartyStats(BaseModel):
    name: str
    played: int
    won: int


class LootStats(BaseModel):
    parties: list[LootPartyStats]


class LootSaveResult(BaseModel):
    id: str
