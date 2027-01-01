from datetime import UTC, datetime, timedelta


def clan_pvp_event(now: datetime, disabled: dict | None = None) -> dict:
    start = now.astimezone(UTC).replace(hour=19, minute=0, second=0, microsecond=0)
    if start <= now:
        start += timedelta(days=1)
    days = disabled if isinstance(disabled, dict) else {}
    while start.weekday() >= 5 or days.get(start.date().isoformat()) is True:
        start += timedelta(days=1)
    return {
        "title": "Clan PVP (19:00)",
        "timestamp": int(start.timestamp() * 1000),
        "type": "clan-pvp",
        "is_pvp": True,
    }
