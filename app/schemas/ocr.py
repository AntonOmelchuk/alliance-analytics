from pydantic import BaseModel, ConfigDict, Field


class OCRParsedEvent(BaseModel):
    model_config = ConfigDict(populate_by_name=True, ser_json_by_alias=True)

    db_key: str = Field(alias="dbKey")
    event_name: str = Field(alias="eventName")
    timestamp_seconds: int = Field(alias="timestampSeconds")
    formatted_utc: str = Field(alias="formattedUtc")
    utc_input_string: str = Field(alias="utcInputString")


class OCRResponse(BaseModel):
    status: str
    data: list[OCRParsedEvent] | None = None
    message: str | None = None
