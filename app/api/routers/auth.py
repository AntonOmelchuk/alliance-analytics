import time

import httpx
from fastapi import APIRouter, HTTPException, Request, status
from firebase_admin import auth as firebase_auth
from firebase_admin import db
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.core.discord_auth import get_verified_discord_id
from app.core.http import get_client_ip
from app.core.web_origins import discord_callback
from app.schemas.auth import AuthResponse, DiscordAuthPayload
from app.services.players import get_registered_cp_names

router = APIRouter(prefix="/api/auth", tags=["Auth"])

DISCORD_TOKEN_URL = "https://discord.com/api/oauth2/token"
DISCORD_USER_URL = "https://discord.com/api/users/@me"


@router.get("/profile/cps", response_model=list[str])
def list_profile_cps(request: Request) -> list[str]:
    if get_verified_discord_id(request) is None:
        raise HTTPException(status_code=401, detail="Discord sign-in is required.")
    return get_registered_cp_names()


@router.post("/discord", response_model=AuthResponse)
async def auth_discord(payload: DiscordAuthPayload, request: Request) -> dict:
    async with httpx.AsyncClient() as client:
        token_res = await client.post(
            DISCORD_TOKEN_URL,
            data={
                "client_id": settings.discord_client_id,
                "client_secret": settings.discord_client_secret,
                "grant_type": "authorization_code",
                "code": payload.code,
                "redirect_uri": discord_callback(
                    request.headers.get("origin"), settings.discord_redirect_uri
                ),
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if token_res.status_code != 200:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Failed to obtain access token from Discord.",
            )

        access_token = token_res.json().get("access_token")
        if not isinstance(access_token, str) or not access_token:
            raise HTTPException(status_code=400, detail="Discord did not return an access token.")
        user_res = await client.get(
            DISCORD_USER_URL,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if user_res.status_code != 200:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Failed to fetch user profile from Discord.",
            )
        discord_user = user_res.json()

    discord_id = str(discord_user["id"])
    username = discord_user.get("username")
    avatar_hash = discord_user.get("avatar")
    avatar_url = (
        f"https://cdn.discordapp.com/avatars/{discord_id}/{avatar_hash}.png"
        if avatar_hash
        else "https://cdn.discordapp.com/embed/avatars/0.png"
    )

    current_ip = get_client_ip(request)
    current_device = request.headers.get("user-agent", "Unknown Device")
    now_ms = int(time.time() * 1000)

    user_ref = db.reference(f"users/{discord_id}")

    def update_login(user: dict | None) -> dict:
        profile = user or {
            "discord_id": discord_id,
            "char_name": "",
            "cp_name": "",
            "is_setup_complete": False,
            "role": "MEMBER",
            "created_at": now_ms,
            "originalIP": current_ip,
            "originalDevice": current_device,
        }
        return {
            **profile,
            "username": username,
            "avatar_url": avatar_url,
            "IPlist": list(dict.fromkeys([*(profile.get("IPlist") or []), current_ip])),
            "devicesList": list(
                dict.fromkeys([*(profile.get("devicesList") or []), current_device])
            ),
            "last_login_at": now_ms,
        }

    user_data = await run_in_threadpool(user_ref.transaction, update_login)
    raw_token = await run_in_threadpool(
        firebase_auth.create_custom_token,
        discord_id,
        developer_claims={
            "discord_id": discord_id,
            "role": user_data.get("role", "MEMBER"),
        },
    )
    firebase_custom_token = (
        raw_token.decode("utf-8") if isinstance(raw_token, bytes) else str(raw_token)
    )

    return {"status": "success", "user": user_data, "token": firebase_custom_token}
