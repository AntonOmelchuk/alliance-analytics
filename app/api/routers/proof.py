import time
from hmac import compare_digest

from fastapi import APIRouter, HTTPException, Request, status
from firebase_admin import auth as firebase_auth
from firebase_admin import db

from app.core.http import get_client_ip
from app.schemas.proof import ProofSubmitPayload, ProofSubmitResponse

router = APIRouter(prefix="/api/proof", tags=["Proof"])


def get_verified_discord_id(request: Request) -> str | None:
    header = request.headers.get("Authorization")
    if not header:
        return None

    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status_code=401, detail="Invalid sign-in token.")

    try:
        claims = firebase_auth.verify_id_token(token)
    except (ValueError, firebase_auth.InvalidIdTokenError) as exc:
        raise HTTPException(status_code=401, detail="Please sign in again.") from exc

    discord_id = claims.get("discord_id")
    if not isinstance(discord_id, str) or discord_id != claims.get("uid") or not discord_id.isdecimal():
        raise HTTPException(status_code=403, detail="Discord sign-in is required for a registered response.")

    return discord_id


@router.post("/submit", response_model=ProofSubmitResponse)
async def submit_afk_proof(payload: ProofSubmitPayload, request: Request) -> dict:
    discord_id = get_verified_discord_id(request)
    now_ms = int(time.time() * 1000)
    active_check = db.reference("active_proof_check").get()

    if not active_check or not active_check.get("is_active"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="There is no active AFK check at the moment.",
        )

    expires_at = active_check.get("expires_at", 0)
    if expires_at and now_ms > expires_at:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The active AFK check has expired.",
        )

    required_code = active_check.get("secret_code")
    if required_code:
        provided_code = payload.secret_code.strip() if payload.secret_code else ""
        if not compare_digest(provided_code.encode(), str(required_code).strip().encode()):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid secret code provided.",
            )

    event_date = active_check.get("event_date")
    event_name = active_check.get("event_name")
    if not event_date or not event_name:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Active proof check lacks event date or event name.",
        )

    history_key = f"{event_date}_{event_name}"
    response_key = discord_id or f"guest_{now_ms}"
    response_data = {
        "char_name": payload.char_name.strip(),
        "cp_name": payload.cp_name.strip(),
        "discord_id": discord_id,
        "ip": get_client_ip(request),
        "timestamp": now_ms,
        "is_guest": discord_id is None,
        "device_info": payload.device_info or {},
    }

    db.reference(f"proof_history/{history_key}/responses/{response_key}").set(response_data)
    return {
        "status": "success",
        "message": "AFK presence confirmed successfully.",
        "data": response_data,
    }
