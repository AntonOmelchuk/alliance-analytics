from typing import Literal

from pydantic import BaseModel, ConfigDict


class ClientDiagnostic(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Literal["runtime_error", "unhandled_rejection", "render_error"]
