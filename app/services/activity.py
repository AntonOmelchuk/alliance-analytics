"""One short-lived snapshot per consenting browser profile, separate from /users."""

import hashlib
import time
from collections import Counter

from firebase_admin import db

from app.schemas.activity import Activity, Environment, Installation

ROOT = "client_activity_v1"
DAY = 86400
RETENTION = 7 * DAY


def record_ref(environment: Environment, client: Installation, uid: str | None):
    scope = f"{uid or 'guest'}:{client.installation}"
    key = hashlib.sha256(scope.encode()).hexdigest()
    return db.reference(f"{ROOT}/{environment}/{key}")


def save(environment: Environment, client: Activity, uid: str | None) -> None:
    # Guests need only aggregate dimensions. Never trust a name, role or clock
    # supplied by a browser, even when the caller has a valid token.
    record = {
        "version": client.version,
        "build": client.build,
        "mode": client.mode,
        "mobile": client.platform in ("iOS", "Android"),
        "lastSeen": int(time.time()),
    }
    if uid:
        profile = db.reference(f"users/{uid}").get() or {}
        record.update(
            nickname=profile.get("char_name") or profile.get("username") or "—",
            platform=client.platform,
            browser=client.browser,
        )
    record_ref(environment, client, uid).set(record)


def overview(environment: Environment, days: int) -> dict:
    cutoff = int(time.time()) - days * DAY
    reports = db.reference(f"{ROOT}/{environment}").get() or {}
    members = []
    guests = Counter()
    dimensions = ("version", "build", "mode", "mobile")
    for record in reports.values():
        if record["lastSeen"] < cutoff:
            continue
        if "nickname" in record:
            fields = (*dimensions, "nickname", "platform", "browser", "lastSeen")
            members.append({field: record[field] for field in fields})
        else:
            guests[tuple(record[key] for key in dimensions)] += 1
    return {
        "members": sorted(members, key=lambda row: row["lastSeen"], reverse=True),
        "guests": [
            {**dict(zip(dimensions, key, strict=True)), "count": count}
            for key, count in guests.items()
        ],
    }


def prune_inactive() -> None:
    cutoff = int(time.time()) - RETENTION

    def remove_if_stale(current):
        # A browser may have checked in since the original snapshot.
        return current if current and current.get("lastSeen", 0) >= cutoff else None

    for environment in ("dev", "production"):
        root = db.reference(f"{ROOT}/{environment}")
        for key, row in (root.get() or {}).items():
            if row.get("lastSeen", 0) < cutoff:
                root.child(key).transaction(remove_if_stale)
