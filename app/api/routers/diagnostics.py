from collections import Counter
from threading import Lock
from time import monotonic

from fastapi import APIRouter, HTTPException, Request, Response
from firebase_admin import db

from app.api.routers.activity import ORIGINS
from app.core.discord_auth import get_verified_discord_id
from app.core.http import get_client_ip
from app.schemas.diagnostics import ClientDiagnostic
from app.services.diagnostics import diagnostics

router = APIRouter(prefix="/api/system", tags=["System diagnostics"])

_lock = Lock()
_window = -1
_requests = Counter()


def diagnostic_origin(request: Request) -> str:
    # Separate limiter: noisy diagnostic clients must not consume launch-report quota.
    global _window
    environment = ORIGINS.get(request.headers.get("origin", ""))
    if not environment:
        raise HTTPException(403, "Unknown reporting origin.")
    with _lock:
        minute = int(monotonic() // 60)
        if _window != minute:
            _requests.clear()
            _window = minute
        client = hash(get_client_ip(request))
        if _requests[client] >= 6 or _requests.total() >= 200:
            raise HTTPException(429, "Please retry later.")
        _requests[client] += 1
    return environment


@router.post("/diagnostics", status_code=204)
def report_diagnostic(payload: ClientDiagnostic, request: Request) -> None:
    environment = diagnostic_origin(request)
    diagnostics.record(environment, "frontend", "ERROR", payload.code)


@router.get("/diagnostics")
def diagnostic_history(request: Request, response: Response) -> dict:
    uid = get_verified_discord_id(request)
    if not uid:
        raise HTTPException(401, "Please sign in.")
    if db.reference(f"users/{uid}/role").get() != "ADMIN":
        raise HTTPException(403, "Administrator access required.")
    response.headers["Cache-Control"] = "private, no-store"
    try:
        rows = diagnostics.history(db.reference)
    except Exception as exc:
        raise HTTPException(503, "Diagnostics unavailable.") from exc
    return {"rows": rows, "retentionDays": 7, "flushIntervalSeconds": 60}
