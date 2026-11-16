from typing import Any

from pydantic import BaseModel, Field


class ProofSubmitPayload(BaseModel):
    cp_name: str = Field(..., description="Selected CP name")
    char_name: str = Field(..., description="Selected or manually entered character name")
    discord_id: str | None = Field(None, description="Discord ID if logged in")
    secret_code: str | None = Field(None, description="Optional 4-digit verification code")
    device_info: dict[str, Any] = Field(
        default_factory=dict,
        description="Client device details",
    )


class ProofResponseData(BaseModel):
    char_name: str
    cp_name: str
    discord_id: str | None = None
    ip: str
    timestamp: int
    is_guest: bool
    device_info: dict[str, Any] = Field(default_factory=dict)


class ProofSubmitResponse(BaseModel):
    status: str = "success"
    message: str
    data: ProofResponseData
