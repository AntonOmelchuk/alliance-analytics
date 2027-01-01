"""Calendar dates for AllyActivities, whose rows run oldest to newest."""

import re
from datetime import UTC, date, datetime

MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
DAY_FIRST = re.compile(r"(\d{1,2})[-./ ]([A-Za-z]{3}|\d{1,2})(?:[-./ ,]+(\d{4}|\d{2}))?")


def utc_today() -> date:
    return datetime.now(UTC).date()


def _parse(value: str, anchor: date) -> date | None:
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return date.fromisoformat(value)
    match = DAY_FIRST.fullmatch(value)
    if not match:
        return None
    day, month, year = match.groups()
    number = int(month) if month.isdigit() else MONTHS.index(month.lower()) + 1
    if year:
        return date(int(year) + (2000 if len(year) == 2 else 0), number, int(day))

    # Infer the most recent possible year, including leap days. A small
    # out-of-order entry should not shift all preceding rows back a year.
    candidate = anchor.year - int(number > anchor.month + 6)
    for y in range(candidate, candidate - 5, -1):
        try:
            return date(y, number, int(day))
        except ValueError:
            if (number, int(day)) != (2, 29):
                break
    return None


def event_dates(records: list[dict], today: date) -> list[str | None]:
    anchor = today
    dates = []
    for event in reversed(records):
        try:
            parsed = _parse(str(event.get("date", "")).strip(), anchor)
        except ValueError:
            parsed = None
        if parsed and parsed <= today:
            anchor = parsed
        dates.append(parsed.isoformat() if parsed else None)
    return dates[::-1]
