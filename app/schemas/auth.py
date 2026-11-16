from typing import Any

from pydantic import BaseModel


class DiscordAuthPayload(BaseModel):
    code: str


class AuthResponse(BaseModel):
    status: str = "success"
    user: dict[str, Any]
    token: str
