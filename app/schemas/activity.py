from typing import Literal

from pydantic import UUID4, BaseModel, ConfigDict, Field

Environment = Literal["dev", "production"]


class Installation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    installation: UUID4


class Activity(Installation):
    version: str = Field(pattern=r"^\d{1,4}\.\d{1,4}\.\d{1,4}$", max_length=14)
    build: str = Field(pattern="^[a-z0-9]{6,40}$", max_length=40)
    platform: Literal["iOS", "Android", "Windows", "macOS", "Linux", "Other"]
    browser: Literal["Chrome", "Safari", "Edge", "Firefox", "Other"]
    mode: Literal["browser", "pwa"]


class Launch(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    version: str = Field(pattern=r"^[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}$", max_length=14)
    build: str = Field(pattern="^[a-z0-9]{6,40}$", max_length=40)
    mode: Literal["browser", "pwa"]
    mobile: bool
