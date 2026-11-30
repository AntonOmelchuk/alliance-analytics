from typing import Literal

from pydantic import BaseModel


class StatusResponse(BaseModel):
    status: Literal["success", "ok", "error"] = "success"


class MessageResponse(StatusResponse):
    message: str


class PingResponse(BaseModel):
    status: Literal["ok"] = "ok"
    message: str = "Backend is awake!"
