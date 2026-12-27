"""Member-level statistics from a configured CP sheet. Never return raw spreadsheet rows."""

from datetime import date, timedelta
from threading import Lock
from time import monotonic

from pydantic import BaseModel

from app.core.config import settings
from app.services.attendance_dates import event_dates, utc_today
from app.services.ig_analytics import IGNORED_MEMBERS
from app.services.players import (
    activity_header,
    cp_csv_url,
    member_columns,
    named_activity_url,
    read_cp_rows,
)


class MemberActivity(BaseModel):
    name: str
    attended_events: int
    total_events: int
    attendance_pct: float
    max_streak: int


class PartyActivity(BaseModel):
    members: list[str]
    periods: dict[int, list[MemberActivity]]


def _summary(name: str, index: int, events: list[tuple[str, list[str]]]) -> MemberActivity:
    attended = streak = best = 0
    for _, row in events:
        mark = row[index].strip().casefold() if index < len(row) else ""
        if mark in {"1", "1.0", "true", "+"}:
            attended += 1
            streak += 1
            best = max(best, streak)
        else:
            streak = 0
    return MemberActivity(
        name=name,
        attended_events=attended,
        total_events=len(events),
        attendance_pct=round(attended * 100 / len(events), 1),
        max_streak=best,
    )


def parse_activity(
    rows: list[list[str]], today: date, *, iron_gates: bool = False
) -> PartyActivity:
    # Some CP templates include two summary rows above the activity header.
    result = PartyActivity(members=[], periods={})
    index = activity_header(rows)
    if index is None:
        return result
    columns = [
        (name, col)
        for name, col in member_columns(rows[index])
        if not iron_gates or name.casefold() not in IGNORED_MEMBERS
    ]
    result.members = [name for name, _ in columns]
    records = [r for r in rows[index + 1 :] if len(r) > 1 and r[0].strip() and r[1].strip()]
    dates = event_dates([{"date": row[1]} for row in records], today)
    events = [
        (day, row)
        for day, row in zip(dates, records, strict=True)
        if day and day <= today.isoformat()
    ]
    events.sort(key=lambda item: item[0])
    for days in (7, 30, 90, 0):
        cutoff = (today - timedelta(days=days - 1)).isoformat() if days else ""
        window = [event for event in events if event[0] >= cutoff]
        if window and columns:
            members = [_summary(name, col, window) for name, col in columns]
            result.periods[days] = sorted(members, key=lambda m: -m.attended_events)
    return result


# Only configured URLs enter the cache. Coalesce concurrent loads for the same sheet.
_cache: dict[tuple[str, bool], tuple[float, date, PartyActivity]] = {}
_locks = [Lock() for _ in range(16)]


def get_party_activity(cp: str) -> PartyActivity:
    iron_gates = "".join(cp.casefold().split()) == "irongates"
    configured = settings.cp_sheet_tab2_url if iron_gates else None
    url = configured or cp_csv_url(cp)
    if not url:
        return PartyActivity(members=[], periods={})
    key = (url, iron_gates)
    with _locks[hash(key) % len(_locks)]:
        today = utc_today()
        cached = _cache.get(key)
        if cached and cached[0] > monotonic() and cached[1] == today:
            return cached[2]
        # Respect a directly linked tab. A plain workbook link needs only one named export.
        named_url = None if configured else named_activity_url(url)
        target = url if configured or "&gid=" in url else named_url
        rows = read_cp_rows(target, cp)
        if named_url and target != named_url and activity_header(rows) is None:
            rows = read_cp_rows(named_url, cp)
        result = parse_activity(rows, today, iron_gates=iron_gates)
        _cache[key] = (monotonic() + 300, today, result)
        return result
