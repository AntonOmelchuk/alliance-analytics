import time
from collections import Counter
from threading import Lock
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from firebase_admin import db

from app.core.discord_auth import get_verified_discord_id
from app.core.http import get_client_ip
from app.core.web_origins import DEV_ORIGIN
from app.schemas.activity import Activity, Environment, Installation, Launch
from app.services import activity

router = APIRouter(prefix="/api/system", tags=["System status"])
ORIGINS: dict[str, Environment] = {
    DEV_ORIGIN: "dev",
    "https://iron-gates.vercel.app": "production",
}

# Bound unauthenticated writes per worker. Buckets live for one minute in RAM.
_lock = Lock()
_window = 0
_requests = Counter()


def report_origin(request: Request) -> Environment:
    global _window
    environment = ORIGINS.get(request.headers.get("origin", ""))
    if not environment:
        raise HTTPException(403, "Unknown reporting origin.")
    with _lock:
        minute = int(time.monotonic() // 60)
        if _window != minute:
            _requests.clear()
            _window = minute
        client = hash(get_client_ip(request))
        if _requests[client] >= 30 or _requests.total() >= 600:
            raise HTTPException(429, "Please retry later.")
        _requests[client] += 1
    return environment


@router.post("/launch", status_code=204)
def launch(payload: Launch, request: Request) -> None:
    if not activity.count_launch(report_origin(request), payload):
        raise HTTPException(429, "Launch bucket limit reached.")


@router.post("/member-version", status_code=204)
def report_version(payload: Launch, request: Request) -> None:
    environment = report_origin(request)
    uid = get_verified_discord_id(request)
    if not uid:
        raise HTTPException(401, "Please sign in.")
    activity.save_member_version(environment, payload, uid)


@router.post("/activity", status_code=204)
def report(payload: Activity, request: Request) -> None:
    environment = report_origin(request)
    activity.save(environment, payload, get_verified_discord_id(request))


@router.post("/activity/remove", status_code=204)
def remove(payload: Installation, request: Request) -> None:
    environment = report_origin(request)
    activity.record_ref(environment, payload, get_verified_discord_id(request)).delete()


@router.get("/status")
def system_status(
    request: Request,
    response: Response,
    environment: Environment,
    period: Literal["day", "week"] = "week",
    scope: Literal["profiles", "launches"] = "profiles",
) -> dict:
    uid = get_verified_discord_id(request)
    if not uid:
        raise HTTPException(401, "Please sign in.")
    if db.reference(f"users/{uid}/role").get() != "ADMIN":
        raise HTTPException(403, "Administrator access required.")
    response.headers["Cache-Control"] = "private, no-store"
    days = 1 if period == "day" else 7
    api = request.app.state.api_totals.snapshot()
    if scope == "launches":
        return {
            "launches": activity.launch_totals(environment, days),
            "members": activity.member_versions(environment, days),
            "api": api,
        }
    # Keep the previous response contract for older cached admin clients.
    return {**activity.overview(environment, days), "api": api}
