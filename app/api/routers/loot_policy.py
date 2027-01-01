from fastapi import APIRouter, HTTPException, Request, Response
from firebase_admin import db

from app.core.discord_auth import get_verified_discord_id
from app.schemas.loot_policy import LootPolicy, LootPolicyUpdate
from app.services import loot_policy

router = APIRouter(prefix="/api/loot", tags=["Loot policy"])


POLICY_ROLES = {"ADMIN", "CO_ADMIN", "CO-ADMIN"}


@router.get("/policy", response_model=LootPolicy)
def get_policy(response: Response) -> LootPolicy:
    response.headers["Cache-Control"] = "no-store"
    return loot_policy.read_policy()


@router.put("/policy", response_model=LootPolicy)
def update_policy(payload: LootPolicyUpdate, request: Request) -> LootPolicy:
    uid = get_verified_discord_id(request)
    if not uid:
        raise HTTPException(401, "Please sign in.")
    role = db.reference(f"users/{uid}/role").get()
    if not isinstance(role, str) or role not in POLICY_ROLES:
        raise HTTPException(403, "Loot policy requires administrator access.")
    return loot_policy.update_policy(payload)
