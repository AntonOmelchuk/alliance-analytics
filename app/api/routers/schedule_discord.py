import json
import os
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, HTTPException, Request
from firebase_admin import db

from app.core.discord_auth import get_verified_discord_id

router = APIRouter(prefix="/api/schedule/discord")
MAX_PNG_BYTES = 8 * 1024 * 1024
VIEW_AND_SEND = (1 << 10) | (1 << 11)


def discord_user(request):
    user_id = get_verified_discord_id(request)
    if not user_id:
        raise HTTPException(401, "Discord sign-in is required.")
    return user_id


def discord_client():
    token = os.getenv("SCHEDULE_DISCORD_BOT_TOKEN")
    if not token:
        raise HTTPException(503, "Discord publishing is unavailable.")
    return httpx.Client(
        base_url="https://discord.com/api/v10",
        headers={"Authorization": f"Bot {token}"},
        timeout=10,
    )


def discord_get(client, path):
    try:
        response = client.get(path)
        if response.status_code in (403, 404):
            return None
        response.raise_for_status()
        return response.json()
    except httpx.HTTPError as exc:
        raise HTTPException(502, "Discord is temporarily unavailable.") from exc


def permitted(guild, roles, member, channel, user_id):
    if guild["owner_id"] == user_id:
        return True

    role_ids = {guild["id"], *member["roles"]}
    permissions = 0
    for role in roles:
        if role["id"] in role_ids:
            permissions |= int(role["permissions"])
    if permissions & (1 << 3):
        return True

    for overwrite_ids, overwrite_type in (
        ({guild["id"]}, 0),
        (role_ids - {guild["id"]}, 0),
        ({user_id}, 1),
    ):
        allow = deny = 0
        for overwrite in channel.get("permission_overwrites", []):
            if overwrite["type"] == overwrite_type and overwrite["id"] in overwrite_ids:
                allow |= int(overwrite["allow"])
                deny |= int(overwrite["deny"])
        permissions = (permissions & ~deny) | allow
    return permissions & VIEW_AND_SEND == VIEW_AND_SEND


def destination(client, guild_id, settings, user_id):
    member = discord_get(client, f"/guilds/{guild_id}/members/{user_id}")
    if not member or member.get("pending"):
        return None
    timeout = member.get("communication_disabled_until")
    if timeout and datetime.fromisoformat(timeout) > datetime.now(timezone.utc):
        return None
    channel = discord_get(client, f"/channels/{settings['channelId']}")
    if not channel or channel.get("guild_id") != guild_id or channel["type"] != 0:
        return None
    guild = discord_get(client, f"/guilds/{guild_id}")
    roles = discord_get(client, f"/guilds/{guild_id}/roles")
    if guild and roles and permitted(guild, roles, member, channel, user_id):
        return {"id": guild_id, "server": guild["name"], "channel": channel["name"]}
    return None


def configured_channels():
    return db.reference("discord_settings/schedule").get() or {}


@router.get("/destinations")
def destinations(request: Request):
    user_id = discord_user(request)
    with discord_client() as client:
        return [
            target
            for guild_id, settings in configured_channels().items()
            if (target := destination(client, guild_id, settings, user_id))
        ]


@router.post("/destinations/{guild_id}")
async def publish(guild_id: str, request: Request):
    from starlette.concurrency import run_in_threadpool

    user_id = await run_in_threadpool(discord_user, request)
    if not guild_id.isascii() or not guild_id.isdecimal():
        raise HTTPException(404, "Unknown Discord server.")
    image = bytearray()
    async for chunk in request.stream():
        if len(image) + len(chunk) > MAX_PNG_BYTES:
            raise HTTPException(413, "The screenshot is too large.")
        image.extend(chunk)
    if request.headers.get("content-type") != "image/png" or not image.startswith(b"\x89PNG\r\n\x1a\n"):
        raise HTTPException(415, "A PNG screenshot is required.")
    return await run_in_threadpool(send_screenshot, guild_id, user_id, bytes(image))


def send_screenshot(guild_id, user_id, image):
    settings = configured_channels().get(guild_id)
    with discord_client() as client:
        if not settings or not destination(client, guild_id, settings, user_id):
            raise HTTPException(403, "You cannot post to this Discord channel.")
        channel_id = settings["channelId"]
        try:
            response = client.post(
                f"/channels/{channel_id}/messages",
                data={"payload_json": json.dumps({
                    "content": "@everyone",
                    "allowed_mentions": {"parse": ["everyone"]},
                })},
                files={"files[0]": ("alliance-schedule.png", image, "image/png")},
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise HTTPException(502, "Discord could not accept the screenshot.") from exc
        return {"url": f"https://discord.com/channels/{guild_id}/{channel_id}/{response.json()['id']}"}
