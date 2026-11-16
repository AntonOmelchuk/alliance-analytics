import time

import httpx
from fastapi import APIRouter, HTTPException, Request, status
from firebase_admin import auth as firebase_auth
from firebase_admin import db

from app.core.config import settings
from app.core.http import get_client_ip
from app.schemas.auth import AuthResponse, DiscordAuthPayload

router = APIRouter(prefix="/api/auth", tags=["Auth"])

DISCORD_TOKEN_URL = "https://discord.com/api/oauth2/token"
DISCORD_USER_URL = "https://discord.com/api/users/@me"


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
                "redirect_uri": settings.discord_redirect_uri,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if token_res.status_code != 200:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Failed to obtain access token from Discord.",
            )

        access_token = token_res.json().get("access_token")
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
    existing_user = user_ref.get()

    if not existing_user:
        user_data = {
            "discord_id": discord_id,
            "username": username,
            "avatar_url": avatar_url,
            "char_name": "",
            "cp_name": "",
            "is_setup_complete": False,
            "role": "MEMBER",
            "created_at": now_ms,
            "originalIP": current_ip,
            "originalDevice": current_device,
            "IPlist": [current_ip],
            "devicesList": [current_device],
            "last_login_at": now_ms,
        }
        user_ref.set(user_data)
    else:
        user_data = existing_user
        ip_list = user_data.get("IPlist", [])
        if current_ip not in ip_list:
            ip_list.append(current_ip)
        devices_list = user_data.get("devicesList", [])
        if current_device not in devices_list:
            devices_list.append(current_device)

        user_ref.update(
            {
                "username": username,
                "avatar_url": avatar_url,
                "IPlist": ip_list,
                "devicesList": devices_list,
                "last_login_at": now_ms,
            }
        )
        user_data["IPlist"] = ip_list
        user_data["devicesList"] = devices_list

    raw_token = firebase_auth.create_custom_token(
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
