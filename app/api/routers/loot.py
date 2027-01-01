from fastapi import APIRouter, HTTPException, Request, Response
from firebase_admin import db

from app.core.discord_auth import get_verified_discord_id
from app.schemas.loot import LootDraw, LootSaveResult, LootStats
from app.services import loot
from app.services.players import get_roster

router = APIRouter(prefix="/api/loot", tags=["Loot history"])

SAVE_ROLES = {
    "ADMIN",
    "CO_ADMIN",
    "CO-ADMIN",
    "ASSISTANT",
    "ALLY_HEAD",
    "ALLY_GENERAL",
    "RAID_CALLER",
    "CP_LEADER",
}


@router.get("/stats", response_model=LootStats)
def stats(response: Response) -> LootStats:
    response.headers["Cache-Control"] = "no-store"
    return LootStats(parties=loot.read_stats())


@router.post("/draws", response_model=LootSaveResult)
def save_draw(payload: LootDraw, request: Request) -> LootSaveResult:
    uid = get_verified_discord_id(request)
    if not uid:
        raise HTTPException(401, "Please sign in.")
    role = db.reference(f"users/{uid}/role").get()
    if not isinstance(role, str) or role not in SAVE_ROLES:
        raise HTTPException(403, "Loot history access required.")

    if payload.mode != "classic":
        raise HTTPException(422, "Use the server-issued weighted draw save endpoint.")

    roster = get_roster()
    active = {party.name.lower() for party in roster if party.status == "active"}
    try:
        loot.save_draw(payload, uid, active or None)
    except loot.DrawConflict as exc:
        raise HTTPException(409, "Draw ID already used.") from exc
    except ValueError as exc:
        if not active:
            raise HTTPException(503, "Alliance roster unavailable.") from exc
        raise HTTPException(422, "Only active alliance CPs can be saved.") from exc
    return LootSaveResult(id=str(payload.id))
