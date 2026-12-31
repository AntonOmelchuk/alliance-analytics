import base64
import logging
from uuid import uuid4

from fastapi import APIRouter, HTTPException, status
from firebase_admin import db

from app.core.config import settings
from app.schemas.push import (
    BroadcastRequest,
    BroadcastResponse,
    MessageStatusResponse,
    PushAlertRequest,
    PushAlertStateResponse,
    PushDeviceRequest,
    PushSubscriptionSchema,
)
from app.services.push_alert_state import (
    AlertLimit,
    DeviceMismatch,
    NoAlertMutation,
    change_alert,
    read_alerts,
    valid_event_key,
    verify_device,
)
from app.services.push_endpoints import is_supported_push_endpoint
from app.services.push_worker import send_notification

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/push", tags=["Push Notifications"])


def get_subscription_key(endpoint: str) -> str:
    return base64.urlsafe_b64encode(endpoint.encode()).decode().replace("=", "")


def _device_reference(data: PushDeviceRequest):
    sub_key = get_subscription_key(data.endpoint)
    if (
        not is_supported_push_endpoint(data.endpoint)
        or len(sub_key) > 768
        or not all(0 < len(key) <= 512 for key in data.keys.model_dump().values())
    ):
        raise HTTPException(status_code=400, detail="Invalid push device.")
    return db.reference(f"push_subscriptions/{sub_key}")


@router.post("/state", response_model=PushAlertStateResponse)
def get_push_state(data: PushDeviceRequest) -> dict:
    try:
        current = _device_reference(data).get()
        verify_device(current, data.endpoint, data.keys.model_dump())
        return {"alerts": read_alerts(current)}
    except DeviceMismatch as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Failed to read push state")
        raise HTTPException(status_code=503, detail="Push state unavailable.") from exc


@router.post("/alert", response_model=PushAlertStateResponse)
def update_push_alert(data: PushAlertRequest) -> dict:
    if not valid_event_key(data.event_id):
        raise HTTPException(status_code=400, detail="Invalid push event ID.")
    revision = uuid4().hex
    try:
        result = _device_reference(data).transaction(
            lambda current: change_alert(
                current,
                endpoint=data.endpoint,
                keys=data.keys.model_dump(),
                event_id=data.event_id,
                alert=data.alert.model_dump() if data.alert is not None else None,
                lang=data.lang,
                discord_id=data.discord_id,
                revision=revision,
            )
        )
        return {"alerts": read_alerts(result)}
    except NoAlertMutation:
        return {"alerts": {}}
    except DeviceMismatch as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except AlertLimit as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Failed to update push alert")
        raise HTTPException(status_code=503, detail="Push state unavailable.") from exc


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
            delivered = send_notification(
                sub_key=str(sub_key),
                sub_data=subscription_info,
                title=data.title,
                body=data.body,
                event_id="admin_broadcast",
            )
            if delivered:
                sent_count += 1
            else:
                failed_count += 1
        except Exception:
            logger.exception("Failed to send broadcast to %s", sub_key)
            failed_count += 1

    return {
        "status": "ok",
        "sent_count": sent_count,
        "failed_count": failed_count,
        "message": f"Sent: {sent_count}, Failed: {failed_count}",
    }

