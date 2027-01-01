from pydantic import BaseModel, ConfigDict, Field


class LootPolicyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    minimum_percent: int = Field(ge=0, le=100, strict=True)


class LootPolicy(LootPolicyUpdate):
    dkp_percent: int = 60
    random_percent: int = 40
