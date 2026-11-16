from fastapi import APIRouter

from app.schemas.common import PingResponse

router = APIRouter(tags=["Health"])


@router.get("/api/ping", response_model=PingResponse)
def ping() -> dict:
    return {"status": "ok", "message": "Backend is awake!"}


@router.head("/api/ping", include_in_schema=False)
def ping_head() -> dict:
    return ping()
