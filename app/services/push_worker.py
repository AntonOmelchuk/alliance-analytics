import json
import logging
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

from firebase_admin import db
from pywebpush import WebPushException, webpush
from requests import Session

from app.core.config import settings
from app.services.clan_pvp import clan_pvp_event
from app.services.push_alert_state import NoAlertMutation, consume_if_unchanged, read_alerts
from app.services.push_endpoints import is_supported_push_endpoint

logger = logging.getLogger(__name__)

PVP_EVENTS = [
    {"name": "Multi Team Battle", "times": ["02:00", "10:00", "18:00"], "type": "mtb"},
    {"name": "Capture The Base", "times": ["04:00", "12:00", "20:00"], "type": "ctb"},
    {"name": "Epic Boss Challenge", "times": ["08:00", "16:00", "00:00"], "type": "ebc"},
    {"name": "Death Match", "times": ["06:00", "14:00", "22:00"], "type": "dm"},
]

EVENT_EMOJIS = {
    "siege": "🏰",
    "ch": "🛡️",
    "mtb": "⚔️",
    "ctb": "🚩",
    "ebc": "🐲",
    "dm": "☠️",
    "qa": "🐜",
    "core": "⚙️",
    "orfen": "🕸️",
    "zaken": "🏴‍☠️",
    "tezza": "🎻",
    "baium": "👑",
    "antharas": "🐉",
    "valakas": "🔥",
}

NOTIFICATIONS_I18N = {
    "en": {
        "title": "{emoji} Reminder: {event_name}",
        "body": "Event starts in {minutes} minutes!",
    },
    "ua": {
        "title": "{emoji} Нагадування: {event_name}",
        "body": "Подія розпочнеться через {minutes} хв!",
    },
}

SENT_TRACKER: set[str] = set()


def get_event_emoji(event_type: str) -> str:
    return EVENT_EMOJIS.get(event_type, "⚡")


def get_notification_text(
    lang: str, event_name: str, minutes: int, event_type: str = ""
) -> tuple[str, str]:
    lang_code = "ua" if str(lang).lower() in {"ua", "uk"} else "en"
    translations = NOTIFICATIONS_I18N[lang_code]
    emoji = get_event_emoji(event_type)
    title = translations["title"].format(emoji=emoji, event_name=event_name)
    body = translations["body"].format(minutes=minutes)
    return title, body


def remove_invalid_subscription(sub_key: str) -> None:
    try:
        db.reference(f"push_subscriptions/{sub_key}").delete()
        logger.info("Removed invalid subscription %s", sub_key)
    except Exception:
        logger.exception("Failed to delete subscription %s", sub_key)


class PushSession(Session):
    def request(self, method, url, **kwargs):
        return super().request(method, url, **{**kwargs, "allow_redirects": False})


def send_notification(sub_key: str, sub_data: dict, title: str, body: str, event_id: str) -> bool:
    try:
        if isinstance(sub_data, str):
            sub_data = json.loads(sub_data)

        endpoint = sub_data.get("endpoint")
        keys = sub_data.get("keys")
        if isinstance(keys, str):
            keys = json.loads(keys)

        if not endpoint or not keys or not isinstance(keys, dict):
            logger.warning("Missing or invalid endpoint/keys for %s", sub_key[:10])
            return False

        if not is_supported_push_endpoint(endpoint):
            logger.warning("Skipped unsupported push endpoint for subscription %s", sub_key[:10])
            return False

        parsed_url = urlparse(endpoint)
        payload = json.dumps({"title": title, "body": body, "eventId": event_id})
        with PushSession() as session:
            webpush(
                subscription_info={
                    "endpoint": endpoint,
                    "keys": {"p256dh": keys.get("p256dh"), "auth": keys.get("auth")},
                },
                data=payload,
                vapid_private_key=settings.vapid_private_key,
                vapid_claims={
                    "sub": settings.vapid_mailto,
                    "aud": f"{parsed_url.scheme}://{parsed_url.netloc}",
                },
                headers={"Urgency": "high", "TTL": "300"},
                ttl=300,
                timeout=10,
                requests_session=session,
            )
        logger.info("Push sent for event '%s' -> %s", event_id, sub_key[:10])
        return True
    except WebPushException as exc:
        logger.warning("WebPushException for %s", sub_key[:10])
        if exc.response is not None and exc.response.status_code in {404, 410}:
            remove_invalid_subscription(sub_key)
    except Exception:
        logger.exception("Failed to send notification to %s", sub_key[:10])
    return False


def _iter_events(events_ref: object):
    if isinstance(events_ref, dict):
        return events_ref.items()
    if isinstance(events_ref, list):
        return [(str(idx), item) for idx, item in enumerate(events_ref) if item]
    return []


def _build_events_schedule(
    events_ref: object, now_utc: datetime, disabled: dict | None = None
) -> dict[str, dict]:
    events_schedule: dict[str, dict] = {}

    for event_id, event_data in _iter_events(events_ref):
        if not event_data or not isinstance(event_data, dict):
            continue
        respawn_ts = event_data.get("respawnTimestamp")
        if not respawn_ts:
            continue
        try:
            ts_val = int(respawn_ts)
            if ts_val < 10_000_000_000:
                ts_val *= 1000
            title_val = (
                event_data.get("event")
                or event_data.get("name")
                or event_data.get("title")
                or event_id
            )
            payload = {
                "title": title_val,
                "timestamp": ts_val,
                "type": event_data.get("type", ""),
                "is_pvp": False,
            }
            if event_data.get("id"):
                events_schedule[event_data["id"]] = payload
            if event_data.get("event"):
                events_schedule[event_data["event"]] = payload
            if event_data.get("name"):
                events_schedule[event_data["name"]] = payload
            events_schedule[str(event_id)] = payload
        except ValueError:
            continue

    for event in PVP_EVENTS:
        event_name = event["name"]
        event_type = event["type"]
        for t_str in event["times"]:
            hours, minutes = map(int, t_str.split(":"))
            event_dt = now_utc.replace(hour=hours, minute=minutes, second=0, microsecond=0)
            if event_dt < now_utc:
                event_dt += timedelta(days=1)
            ts_ms = int(event_dt.timestamp() * 1000)
            payload = {
                "title": f"{event_name} ({t_str})",
                "timestamp": ts_ms,
                "type": event_type,
                "is_pvp": True,
            }
            events_schedule[f"{event_name}-{t_str}"] = payload
            existing = events_schedule.get(event_name)
            if existing is None or ts_ms < existing["timestamp"]:
                events_schedule[event_name] = payload

    events_schedule["clan-pvp"] = clan_pvp_event(now_utc, disabled)
    return events_schedule


def _consume_alert(sub_key: str, event_key: str, alert_info: dict) -> None:
    try:
        db.reference(f"push_subscriptions/{sub_key}").transaction(
            lambda current: consume_if_unchanged(current, event_key, alert_info)
        )
    except NoAlertMutation:
        return
    except Exception:
        logger.exception("Failed to remove dynamic alert '%s'", event_key)


async def check_and_send_push_notifications() -> None:
    if len(SENT_TRACKER) > 2000:
        SENT_TRACKER.clear()

    now_utc = datetime.now(UTC)
    current_timestamp_ms = int(now_utc.timestamp() * 1000)
    logger.info("Push worker run at %s", now_utc.strftime("%Y-%m-%d %H:%M:%S UTC"))

    try:
        regroups = db.reference("regroups").get() or {}
        subs_ref = db.reference("push_subscriptions").get() or {}
    except Exception:
        logger.exception("Failed to fetch data from Firebase")
        return

    if not subs_ref:
        logger.warning("No active subscriptions found")
        return

    clan = regroups.get("clanPvp")
    disabled = clan.get("disabled") if isinstance(clan, dict) else None
    events_schedule = _build_events_schedule(regroups.get("events"), now_utc, disabled)
    logger.info("Processing %s subscription(s)", len(subs_ref))

    for sub_key, sub_data in _iter_events(subs_ref):
        if not isinstance(sub_data, dict):
            continue

        endpoint = sub_data.get("endpoint", "")
        alerts = read_alerts(sub_data)
        user_lang = sub_data.get("lang", "en")

        for event_key in list(alerts.keys()):
            alert_info = alerts[event_key]
            if event_key not in events_schedule:
                logger.debug("Alert '%s' is not in the active schedule", event_key)
                continue

            event = events_schedule[event_key]
            respawn_ts = event["timestamp"]
            recurring = event.get("is_pvp", False)
            revision = alert_info.get("revision", "")
            dedup_key = f"{endpoint}_{event_key}_{respawn_ts}_{revision}"

            if dedup_key in SENT_TRACKER or (not recurring and respawn_ts <= current_timestamp_ms):
                if not recurring:
                    _consume_alert(sub_key, event_key, alert_info)
                continue

            lead_time_min = alert_info.get("leadTimeMinutes", 30)
            diff_seconds = (respawn_ts - current_timestamp_ms) / 1000
            target_seconds = lead_time_min * 60
            is_time_to_send = -120 <= (target_seconds - diff_seconds) <= 60
            if not is_time_to_send:
                continue

            title, body = get_notification_text(
                lang=user_lang,
                event_name=event["title"],
                minutes=lead_time_min,
                event_type=event.get("type", ""),
            )
            delivered = send_notification(
                sub_key=sub_key,
                sub_data=sub_data,
                title=title,
                body=body,
                event_id=event_key,
            )
            if delivered:
                SENT_TRACKER.add(dedup_key)
                if not recurring:
                    _consume_alert(sub_key, event_key, alert_info)

    logger.info("Push worker complete")

