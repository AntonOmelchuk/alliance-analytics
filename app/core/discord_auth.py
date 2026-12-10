from fastapi import HTTPException, Request
from firebase_admin import auth as firebase_auth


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
    if (
        claims.get("firebase", {}).get("sign_in_provider") != "custom"
        or not isinstance(discord_id, str)
        or discord_id != claims.get("uid")
        or not discord_id.isdecimal()
    ):
        raise HTTPException(status_code=403, detail="Discord sign-in is required.")

    return discord_id
