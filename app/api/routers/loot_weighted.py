from fastapi import APIRouter, HTTPException, Request, Response
from firebase_admin import db

from app.api.routers.loot import SAVE_ROLES
from app.core.discord_auth import get_verified_discord_id
from app.schemas.loot import LootDraw, LootSaveResult, WeightedRollRequest, WeightedSelection
from app.schemas.loot_weighted import WeightedPreview, WeightedSaveRequest
from app.services import loot, loot_weighted, weekly_loot_points

router = APIRouter(prefix="/api/loot/weighted", tags=["Weighted loot"])


def saver(request: Request, *, required: bool = False) -> str | None:
    uid = get_verified_discord_id(request)
    if uid is not None:
        role = db.reference(f"users/{uid}/role").get()
        if isinstance(role, str) and role in SAVE_ROLES:
            return uid
    if required:
        raise HTTPException(403 if uid else 401, "Loot history access required.")
    return None


@router.get("/preview", response_model=WeightedPreview)
def preview(response: Response, refresh: bool = False) -> WeightedPreview:
    response.headers["Cache-Control"] = "no-store"
    try:
        return loot_weighted.preview(refresh=refresh)
    except weekly_loot_points.WeeklyPointsUnavailable as exc:
        raise HTTPException(503, "Weekly points unavailable.") from exc


@router.post("/roll", response_model=LootDraw)
def roll(payload: WeightedRollRequest, request: Request) -> LootDraw:
    uid = saver(request, required=bool(request.headers.get("Authorization")))
    try:
        return loot_weighted.roll(payload, uid)
    except loot_weighted.PreviewChanged as exc:
        raise HTTPException(409, "Weekly points or policy changed. Refresh preview.") from exc
    except weekly_loot_points.WeeklyPointsUnavailable as exc:
        raise HTTPException(503, "Weekly points unavailable.") from exc
    except ValueError as exc:
        raise HTTPException(422, "Invalid or ineligible participants.") from exc


@router.post("/queue", response_model=list[str])
def queue(payload: WeightedSelection) -> list[str]:
    try:
        return loot_weighted.queue(payload)
    except loot_weighted.PreviewChanged as exc:
        raise HTTPException(409, "Weekly points or policy changed. Refresh preview.") from exc
    except weekly_loot_points.WeeklyPointsUnavailable as exc:
        raise HTTPException(503, "Weekly points unavailable.") from exc
    except ValueError as exc:
        raise HTTPException(422, "Invalid or ineligible participants.") from exc


@router.post("/save", response_model=LootSaveResult)
def save(payload: WeightedSaveRequest, request: Request) -> LootSaveResult:
    uid = saver(request, required=True)
    try:
        loot_weighted.save_prepared(payload.id, uid)
    except (loot.DrawConflict, loot_weighted.PendingUnavailable) as exc:
        raise HTTPException(409, "Draw is unavailable or was replaced.") from exc
    return LootSaveResult(id=str(payload.id))
