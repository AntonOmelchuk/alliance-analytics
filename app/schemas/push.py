from pydantic import BaseModel, ConfigDict, Field


class PushKeys(BaseModel):
    p256dh: str
    auth: str


class AlertSettings(BaseModel):
    leadTimeMinutes: int = Field(default=30, ge=5, le=60)


class PushSubscriptionSchema(BaseModel):
    endpoint: str
    keys: PushKeys
    alerts: dict[str, AlertSettings] = Field(default_factory=dict)
    lang: str | None = "en"
    discord_id: str | None = None

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "endpoint": "https://fcm.googleapis.com/fcm/send/...",
                "keys": {"p256dh": "BIP...", "auth": "17X..."},
                "alerts": {
                    "zaken": {"leadTimeMinutes": 30},
                    "Capture The Base": {"leadTimeMinutes": 10},
                },
            }
        }
    )


class BroadcastRequest(BaseModel):
    title: str
    body: str
    admin_secret: str


class MessageStatusResponse(BaseModel):
    status: str
    message: str


class BroadcastResponse(BaseModel):
    status: str = "ok"
    sent_count: int = 0
    failed_count: int | None = None
    message: str



class PushDeviceRequest(BaseModel):
    endpoint: str = Field(min_length=1, max_length=4096)
    keys: PushKeys


class PushAlertRequest(PushDeviceRequest):
    event_id: str = Field(min_length=1, max_length=256)
    alert: AlertSettings | None
    lang: str | None = "en"
    discord_id: str | None = None


class PushAlertStateResponse(BaseModel):
    alerts: dict[str, AlertSettings] = Field(default_factory=dict)
