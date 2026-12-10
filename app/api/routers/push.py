import base64
import logging

from fastapi import APIRouter, HTTPException, status
from firebase_admin import db

from app.core.config import settings
from app.schemas.push import (
    BroadcastRequest,
    BroadcastResponse,
    MessageStatusResponse,
    PushSubscriptionSchema,
)
from app.services.push_endpoints import is_supported_push_endpoint
from app.services.push_worker import send_notification

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/push", tags=["Push Notifications"])


def get_subscription_key(endpoint: str) -> str:
    return base64.urlsafe_b64encode(endpoint.encode()).decode().replace("=", "")


@router.post("/subscribe", response_model=MessageStatusResponse)
async def subscribe_to_push(data: PushSubscriptionSchema) -> dict:
    if not is_supported_push_endpoint(data.endpoint):
        raise HTTPException(status_code=400, detail="Unsupported push endpoint.")

    if len(data.alerts) > 5:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Maximum limit of 5 active alerts reached.",
        )

    sub_key = get_subscription_key(data.endpoint)
    payload = {
        "endpoint": data.endpoint,
        "keys": data.keys.model_dump(),
        "alerts": {key: value.model_dump() for key, value in data.alerts.items()},
        "lang": data.lang,
        "discord_id": data.discord_id,
    }

    try:
        db.reference(f"push_subscriptions/{sub_key}").set(payload)
    except Exception as exc:
        logger.exception("Failed to write push subscription")
        raise HTTPException(status_code=500, detail=f"Firebase write error: {exc}") from exc

    return {"status": "ok", "message": "Subscription saved successfully"}


@router.delete("/unsubscribe", response_model=MessageStatusResponse)
async def unsubscribe_push(endpoint: str) -> dict:
    sub_key = get_subscription_key(endpoint)
    try:
        db.reference(f"push_subscriptions/{sub_key}").delete()
    except Exception as exc:
        logger.exception("Failed to delete push subscription")
        raise HTTPException(status_code=500, detail=f"Firebase delete error: {exc}") from exc

    return {"status": "ok", "message": "Subscription removed"}


@router.post("/broadcast", response_model=BroadcastResponse)
async def send_broadcast_push(data: BroadcastRequest) -> dict:
    if not settings.admin_secret_key or data.admin_secret != settings.admin_secret_key:
        raise HTTPException(status_code=403, detail="Unauthorized")

    try:
        subs_ref = db.reference("push_subscriptions").get() or {}
    except Exception as exc:
        logger.exception("Failed to fetch subscriptions")
        raise HTTPException(status_code=500, detail=f"Firebase error: {exc}") from exc

    if not subs_ref:
        return {
            "status": "ok",
            "sent_count": 0,
            "failed_count": 0,
            "message": "No active subscriptions found",
        }

    if isinstance(subs_ref, dict):
        items = list(subs_ref.items())
    elif isinstance(subs_ref, list):
        items = [(str(idx), val) for idx, val in enumerate(subs_ref) if val]
    else:
        items = []

    sent_count = 0
    failed_count = 0
    for sub_key, sub_data in items:
        try:
            if not isinstance(sub_data, dict):
                failed_count += 1
                continue
            subscription_info = sub_data.get("subscription") or sub_data
            send_notification(
                sub_key=str(sub_key),
                sub_data=subscription_info,
                title=data.title,
                body=data.body,
                event_id="admin_broadcast",
            )
            sent_count += 1
        except Exception:
            logger.exception("Failed to send broadcast to %s", sub_key)
            failed_count += 1

    return {
        "status": "ok",
        "sent_count": sent_count,
        "failed_count": failed_count,
        "message": f"Sent: {sent_count}, Failed: {failed_count}",
    }
