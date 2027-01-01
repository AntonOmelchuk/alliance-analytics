"""Device-scoped alert mutations, shared by the API and push worker."""

import json
from hmac import compare_digest
from uuid import uuid4


class DeviceMismatch(ValueError):
    pass


class AlertLimit(ValueError):
    pass


class NoAlertMutation(Exception):
    """Abort a transaction without writing or recreating a subscription."""


def valid_event_key(key: str) -> bool:
    return bool(key) and len(key.encode("utf-8")) <= 768 and not any(
        c in ".$#[]/" or ord(c) < 32 or ord(c) == 127 for c in key
    )


def verify_device(current: dict | None, endpoint: str, keys: dict) -> None:
    if current is None:
        return

    stored = current.get("keys") if isinstance(current, dict) else None
    if isinstance(stored, str):
        try:
            stored = json.loads(stored)
        except ValueError:
            stored = None
    if not isinstance(stored, dict) or current.get("endpoint") != endpoint:
        raise DeviceMismatch("Subscription credentials do not match.")
    if not all(
        isinstance(stored.get(key), str)
        and isinstance(keys.get(key), str)
        and compare_digest(stored[key].encode(), keys[key].encode())
        for key in ("p256dh", "auth")
    ):
        raise DeviceMismatch("Subscription credentials do not match.")


def read_alerts(current: dict | None) -> dict:
    alerts = (current or {}).get("alerts") or {}
    if not isinstance(alerts, dict):
        return {}
    return {
        key: value
        for key, value in alerts.items()
        if isinstance(value, dict)
        and isinstance(value.get("leadTimeMinutes"), int)
        and 5 <= value["leadTimeMinutes"] <= 60
    }


def change_alert(
    current: dict | None,
    *,
    endpoint: str,
    keys: dict,
    event_id: str,
    alert: dict | None,
    lang: str | None,
    discord_id: str | None,
    revision: str | None = None,
) -> dict:
    verify_device(current, endpoint, keys)
    if current is None and alert is None:
        raise NoAlertMutation
    alerts = read_alerts(current)
    if alert is None:
        alerts.pop(event_id, None)
    else:
        if event_id not in alerts and len(alerts) >= 5:
            raise AlertLimit("Maximum limit of 5 active alerts reached.")
        alerts[event_id] = {**alert, "revision": revision or uuid4().hex}

    return {
        **(current or {}),
        "endpoint": endpoint,
        "keys": keys,
        "alerts": alerts,
        "lang": lang,
        "discord_id": discord_id,
    }


def consume_if_unchanged(current: dict | None, event_id: str, expected: dict) -> dict:
    """Remove one matching alert at the parent; Firebase transactions reject None."""
    alerts = current.get("alerts") if isinstance(current, dict) else None
    if not isinstance(alerts, dict) or alerts.get(event_id) != expected:
        raise NoAlertMutation
    remaining = {key: value for key, value in alerts.items() if key != event_id}
    return {**current, "alerts": remaining}
