from datetime import date
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response
from firebase_admin import db

from app.api.routers.loot_policy import POLICY_ROLES
from app.core.discord_auth import get_verified_discord_id
from app.schemas.loot import LootDraw, LootSaveResult, WeightedRollRequest
from app.schemas.loot_admin import (
    LootHistory,
    LootModeFilter,
    LootRecord,
    LootScope,
    LootVoidRequest,
    ManualLootRequest,
)
from app.schemas.loot_weighted import WeightedSaveRequest
from app.services import loot, loot_admin, loot_weighted, weekly_loot_points
from app.services.players import get_roster

router = APIRouter(prefix="/api/loot/admin", tags=["Loot administration"])


def administrator(request: Request) -> str:
    uid = get_verified_discord_id(request)
    if not uid:
        raise HTTPException(401, "Please sign in.")
    role = db.reference(f"users/{uid}/role").get()
    if not isinstance(role, str) or role not in POLICY_ROLES:
        raise HTTPException(403, "Loot administration access required.")
    return uid


@router.get("/history", response_model=LootHistory)
def history(
    request: Request,
    response: Response,
    scope: LootScope = "official",
    mode: LootModeFilter = "all",
    cp: str = Query("", max_length=128),
    start: date | None = None,
    end: date | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
) -> LootHistory:
    administrator(request)
    response.headers["Cache-Control"] = "no-store"
    if start and end and start > end:
        raise HTTPException(422, "Start date must precede end date.")
    return loot_admin.history(scope, mode, cp, start, end, offset, limit)


@router.post("/history/manual", response_model=LootSaveResult)
def manual(payload: ManualLootRequest, request: Request) -> LootSaveResult:
    uid = administrator(request)
    try:
        loot_admin.save_manual(payload, uid)
    except loot.DrawConflict as exc:
        raise HTTPException(409, "A matching draw already exists or ID was used.") from exc
    return LootSaveResult(id=str(payload.draw.id))


@router.get("/history/{id}", response_model=LootRecord)
def detail(
    id: UUID, request: Request, response: Response, scope: LootScope = "official"
) -> LootRecord:
    administrator(request)
    response.headers["Cache-Control"] = "no-store"
    try:
        return loot_admin.detail(scope, id)
    except loot_admin.RecordNotFound as exc:
        raise HTTPException(404, "Saved draw not found.") from exc


@router.post("/history/{id}/void", response_model=LootSaveResult)
def void(id: UUID, payload: LootVoidRequest, request: Request) -> LootSaveResult:
    uid = administrator(request)
    try:
        loot_admin.void_draw(id, uid, payload.reason)
    except loot_admin.RecordNotFound as exc:
        raise HTTPException(404, "Official draw not found.") from exc
    return LootSaveResult(id=str(id))


@router.delete("/test/history/{id}", response_model=LootSaveResult)
def delete_test(id: UUID, request: Request) -> LootSaveResult:
    uid = administrator(request)
    try:
        loot_admin.delete_test(id, uid)
    except loot_admin.RecordNotFound as exc:
        raise HTTPException(404, "Test draw not found.") from exc
    return LootSaveResult(id=str(id))


@router.post("/test/draws", response_model=LootSaveResult)
def save_test_classic(payload: LootDraw, request: Request) -> LootSaveResult:
    uid = administrator(request)
    if payload.mode != "classic":
        raise HTTPException(422, "Use the server-issued test weighted save endpoint.")
    roster = get_roster()
    active = {party.name.lower() for party in roster if party.status == "active"}
    try:
        loot.save_draw(payload, uid, active or None, test=True)
    except loot.DrawConflict as exc:
        raise HTTPException(409, "Draw ID already used or deleted.") from exc
    except ValueError as exc:
        if not active:
            raise HTTPException(503, "Alliance roster unavailable.") from exc
        raise HTTPException(422, "Only active alliance CPs can be saved.") from exc
    return LootSaveResult(id=str(payload.id))


@router.post("/test/weighted/roll", response_model=LootDraw)
def roll_test_weighted(payload: WeightedRollRequest, request: Request) -> LootDraw:
    uid = administrator(request)
    try:
        return loot_weighted.roll(payload, uid, test=True)
    except loot_weighted.PreviewChanged as exc:
        raise HTTPException(409, "Weekly points or policy changed. Refresh preview.") from exc
    except weekly_loot_points.WeeklyPointsUnavailable as exc:
        raise HTTPException(503, "Weekly points unavailable.") from exc
    except ValueError as exc:
        raise HTTPException(422, "Invalid or ineligible participants.") from exc


@router.post("/test/weighted/save", response_model=LootSaveResult)
def save_test_weighted(payload: WeightedSaveRequest, request: Request) -> LootSaveResult:
    uid = administrator(request)
    try:
        loot_weighted.save_prepared(payload.id, uid, test=True)
    except (loot.DrawConflict, loot_weighted.PendingUnavailable) as exc:
        raise HTTPException(409, "Draw is unavailable, was replaced or deleted.") from exc
    return LootSaveResult(id=str(payload.id))
