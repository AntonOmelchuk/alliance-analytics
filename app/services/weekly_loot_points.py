"""Raw AllyActivities points, independent of total DKP balances and event modifiers."""

from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation

import pandas as pd

from app.core.config import settings
from app.services import dashboard, data_processor, loot_policy
from app.services.attendance_dates import event_dates
from app.services.players import get_roster

# Temporary AllyActivities -> Ally Panorama spelling fixes. Remove when the
# spreadsheet names agree (keep roster identities and historical draw names intact).
TEMPORARY_CP_ALIASES = {"arian": "aryan", "miki": "mikimik"}


class WeeklyPointsUnavailable(Exception):
    pass


def raw_points(value: object) -> Decimal:
    text = str(value).strip()
    if not text or pd.isna(value):
        return Decimal(0)
    try:
        value = Decimal(text.replace(",", ""))
    except InvalidOperation as exc:
        raise WeeklyPointsUnavailable("Invalid weekly points cell") from exc
    if not value.is_finite() or value < 0 or value > 10000 or value.as_tuple().exponent < -6:
        raise WeeklyPointsUnavailable("Invalid weekly points cell")
    return value


def summarize_week(
    frame: pd.DataFrame,
    active_names: set[str],
    start: str,
    end: str,
    today: date,
    *,
    excluded_names: set[str] | None = None,
) -> tuple[dict[str, Decimal], Decimal, int]:
    """Half-open UTC date range; reference is the highest weekly CP total."""
    if frame.shape[0] < 5 or frame.shape[1] <= data_processor.FIRST_CP_COLUMN:
        raise WeeklyPointsUnavailable("Missing AllyActivities rows")
    headers = [str(value).strip().lower() for value in frame.iloc[3, :5]]
    if headers[:3] != ["total players", "ally action", "date"]:
        raise WeeklyPointsUnavailable("Unexpected AllyActivities headers")

    cp_headers = {
        index: str(raw).strip().lower()
        for index, raw in enumerate(frame.iloc[3, data_processor.FIRST_CP_COLUMN :], start=5)
    }
    columns: dict[str, int] = {}
    for index, name in cp_headers.items():
        if name in active_names:
            if name in columns:
                raise WeeklyPointsUnavailable("Duplicate CP columns")
            columns[name] = index

    # Always prefer exact roster matches; never count both spellings or bypass exclusions.
    exact_names = set(columns)
    for index, name in cp_headers.items():
        target = TEMPORARY_CP_ALIASES.get(name)
        if (
            target is None
            or name in active_names
            or name in (excluded_names or ())
            or target not in active_names
            or target in exact_names
        ):
            continue
        if target in columns:
            raise WeeklyPointsUnavailable("Duplicate CP columns")
        columns[target] = index
    if not columns:
        raise WeeklyPointsUnavailable("No matching active CP columns")

    rows = [
        row
        for row in frame.iloc[4:].itertuples(index=False, name=None)
        if str(row[1]).strip() and str(row[2]).strip()
    ]
    days = event_dates([{"date": str(row[2]).strip()} for row in rows], today)
    points = dict.fromkeys(columns, Decimal(0))
    events = 0
    for row, day in zip(rows, days, strict=True):
        if not day or not start <= day < end:
            continue
        values = {name: raw_points(row[index]) for name, index in columns.items()}
        for name, value in values.items():
            points[name] += value
        events += 1
    reference = max(points.values(), default=Decimal(0))
    if not events or reference <= 0:
        raise WeeklyPointsUnavailable("No positive weekly points")
    return points, reference, events


def load_source():
    if not settings.time_series_csv_url:
        raise WeeklyPointsUnavailable("AllyActivities source not configured")
    frame = data_processor.read_dashboard_csv(
        settings.time_series_csv_url, header=None, dtype=str, keep_default_na=False
    )
    exclusions = data_processor.get_cp_ignore_list(
        strict=True
    ) | data_processor.get_inactive_cp_list(strict=True)
    return frame, exclusions


source = dashboard.DashboardCache(load_source)


def weekly_points(now: datetime | None = None, *, refresh: bool = False):
    now = (now or datetime.now(UTC)).astimezone(UTC)
    start, end = loot_policy.completed_week(now)
    try:
        snapshot = source.get(refresh)
        if snapshot["updated_at"] < end.timestamp():
            snapshot = source.get(True)
        if snapshot["stale"] or snapshot["updated_at"] < end.timestamp():
            raise WeeklyPointsUnavailable("Weekly source is stale")
        roster = get_roster()
        frame, exclusions = snapshot["data"]
        active = {party.name.lower(): party.name for party in roster if party.status == "active"}
        names = set(active) - exclusions
        points, reference, events = summarize_week(
            frame,
            names,
            start.date().isoformat(),
            end.date().isoformat(),
            now.date(),
            excluded_names=exclusions,
        )
    except dashboard.SnapshotUnavailable as exc:
        raise WeeklyPointsUnavailable("Weekly source unavailable") from exc
    return start.date(), end.date(), active, points, reference, events
