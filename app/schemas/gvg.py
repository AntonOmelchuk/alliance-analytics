from pydantic import BaseModel, ConfigDict, Field


class GvgMember(BaseModel):
    model_config = ConfigDict(populate_by_name=True, ser_json_by_alias=True)

    name: str
    class_name: str = Field(alias="class")
    info: str = ""
    assigned_bishop: str = ""
    heal_targets: list[str] = Field(default_factory=list)


class GvgRosterResponse(BaseModel):
    status: str = "success"
    total_members: int
    roster: list[GvgMember]
