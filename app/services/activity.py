"""Daily launch counts, latest member builds and separate legacy opt-in diagnostics."""

import hashlib
import time
from collections import Counter

from firebase_admin import db

from app.schemas.activity import Activity, Environment, Installation, Launch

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

    first_day = int(time.time()) // DAY - 6
    for environment in ("dev", "production"):
        launches = db.reference(f"{ROOT}/launches/{environment}")
        for day in launches.get() or {}:
            if day < f"d{first_day}":
                launches.child(day).delete()
        members = db.reference(f"{ROOT}/versions/{environment}")
        for key, report in (members.get() or {}).items():
            if report["day"] < first_day:
                members.child(key).transaction(
                    lambda current: current if current and current["day"] >= first_day else None
                )
        root = db.reference(f"{ROOT}/{environment}")
        for key, row in (root.get() or {}).items():
            if row.get("lastSeen", 0) < cutoff:
                root.child(key).transaction(remove_if_stale)


def count_launch(environment: Environment, payload: Launch) -> bool:
    # A single bounded map per UTC day. Transactions retry concurrent increments
    # across workers. No installation ID, user lookup or timestamp per launch.
    day = int(time.time()) // DAY
    key = (
        f"{payload.version.replace('.', '_')}:{payload.build}:{payload.mode}:{int(payload.mobile)}"
    )

    def increment(current):
        counts = current or {}
        if key in counts or len(counts) < 256:
            counts[key] = counts.get(key, 0) + 1
        return counts

    result = db.reference(f"{ROOT}/launches/{environment}/d{day}").transaction(increment)
    return key in result


def launch_totals(environment: Environment, days: int) -> list[dict]:
    today = int(time.time()) // DAY
    totals = Counter()
    by_day = db.reference(f"{ROOT}/launches/{environment}").get() or {}
    for day in range(today - days + 1, today + 1):
        totals.update(by_day.get(f"d{day}", {}))
    rows = []
    for key, count in totals.most_common():
        version, build, mode, mobile = key.split(":")
        rows.append(
            {
                "version": version.replace("_", "."),
                "build": build,
                "mode": mode,
                "mobile": mobile == "1",
                "count": count,
            }
        )
    return rows


def save_member_version(environment: Environment, payload: Launch, uid: str) -> None:
    # Keep just the latest build for mobile and desktop separately. No client
    # identifier, exact time, navigation history or per-launch member records.
    nickname = db.reference(f"users/{uid}/char_name").get()
    if not nickname:
        nickname = db.reference(f"users/{uid}/username").get()
    if not isinstance(nickname, str) or not nickname.strip():
        return
    key = hashlib.sha256(f"{uid}:{payload.mobile}".encode()).hexdigest()
    db.reference(f"{ROOT}/versions/{environment}/{key}").set(
        {**payload.model_dump(), "nickname": nickname, "day": int(time.time()) // DAY}
    )


def member_versions(environment: Environment, days: int) -> list[dict]:
    first_day = int(time.time()) // DAY - days + 1
    reports = db.reference(f"{ROOT}/versions/{environment}").get() or {}
    fields = ("nickname", "build", "version", "mobile", "mode")
    rows = [
        {field: report[field] for field in fields}
        for report in reports.values()
        if report["day"] >= first_day
    ]
    return sorted(rows, key=lambda row: (row["nickname"].casefold(), row["mobile"]))
