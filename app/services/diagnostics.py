"""Bounded, privacy-preserving diagnostics; no exception messages or request data."""

import logging
from threading import Lock
from time import time

DAY = 86400
RETENTION_DAYS = 7
ROOT = "client_activity_v1/diagnostics"
MAX_GROUPS = 256
MAX_COUNT = 1_000_000
LEVELS = ("WARNING", "ERROR", "CRITICAL")
SOURCES = ("shared", "production", "dev")
CLIENT_CODES = ("runtime_error", "unhandled_rejection", "render_error")
MODULES = {
    "app.services.players": "google_sheets",
    "app.core.sheets": "google_sheets",
    "app.services.alliance_roster": "google_sheets",
    "app.services.data_processor": "analytics",
    "app.services.dashboard": "analytics",
    "app.services.ig_analytics": "analytics",
    "app.services.iron_gates": "analytics",
    "app.core.firebase": "firebase",
    "app.services.push_worker": "push",
    "app.api.routers.push": "push",
    "app.api.routers.ocr": "ocr",
    "app.api.routers.schedule_discord": "discord",
}
API_CODES = {
    "/api/cp-players": "cp_players",
    "/api/cp-activity": "cp_activity",
    "/api/alliance-stats": "alliance_stats",
    "/api/epics": "epics",
}


def _valid_labels(source, service, level, code):
    if source not in SOURCES or level not in LEVELS or not isinstance(code, str):
        return False
    if service == "frontend":
        return source != "shared" and code in CLIENT_CODES
    if source != "shared":
        return False
    if service == "api":
        prefix, _, status = code.rpartition("_")
        return (
            prefix in (*API_CODES.values(), "other_api")
            and status.isdecimal()
            and len(status) == 3
            and 500 <= int(status) < 600
        )
    return any(
        service == value and code == name.rsplit(".", 1)[-1] for name, value in MODULES.items()
    )


def _merge(current, incoming):
    result = dict(current or {})
    for key, row in incoming.items():
        if key not in result and len(result) >= MAX_GROUPS:
            continue
        old = result.get(key, {})
        result[key] = {
            **row,
            "count": min(MAX_COUNT, old.get("count", 0) + row["count"]),
            "lastSeen": max(old.get("lastSeen", 0), row["lastSeen"]),
        }
    return result


class Diagnostics:
    def __init__(self):
        self._lock = Lock()
        self._flush_lock = Lock()
        self._pending = {}

    def record(self, source, service, level, code, *, now=None):
        if not _valid_labels(source, service, level, code):
            return
        # All callers supply fixed, server-defined labels, never a raw URL/message.
        stamp = int(time() if now is None else now)
        day = stamp // DAY
        key = ":".join((source, service, level, code))
        row = dict(source=source, service=service, level=level, code=code, count=1, lastSeen=stamp)
        with self._lock:
            self._pending = {
                date: rows
                for date, rows in self._pending.items()
                if date >= day - RETENTION_DAYS + 1
            }
            self._pending[day] = _merge(self._pending.get(day), {key: row})

    def flush(self, reference, *, now=None):
        """No database operation when idle. Merge counters atomically across workers."""
        if not self._flush_lock.acquire(blocking=False):
            return
        try:
            today = int(time() if now is None else now) // DAY
            with self._lock:
                pending, self._pending = self._pending, {}
            for day, rows in pending.items():
                if day < today - RETENTION_DAYS + 1:
                    continue
                try:
                    reference(f"{ROOT}/d{day}").transaction(
                        lambda current, batch=rows: _merge(current, batch)
                    )
                except Exception:
                    # Best effort: a failed diagnostic write cannot fail an API request.
                    # No logging here, to prevent a feedback loop.
                    with self._lock:
                        self._pending[day] = _merge(self._pending.get(day), rows)
        finally:
            self._flush_lock.release()

    def history(self, reference, *, now=None):
        today = int(time() if now is None else now) // DAY
        cutoff = today - RETENTION_DAYS + 1
        stored = reference(ROOT).get() or {}
        result = []
        for day in range(cutoff, today + 1):
            for row in (stored.get(f"d{day}") or {}).values():
                if not isinstance(row, dict):
                    continue
                source, service, level, code = (
                    row.get(key) for key in ("source", "service", "level", "code")
                )
                count, stamp = row.get("count"), row.get("lastSeen")
                if not _valid_labels(source, service, level, code):
                    continue
                if (
                    type(count) is not int
                    or not 1 <= count <= MAX_COUNT
                    or type(stamp) is not int
                    or stamp // DAY != day
                ):
                    continue
                result.append(
                    dict(
                        source=source,
                        service=service,
                        level=level,
                        code=code,
                        count=count,
                        lastSeen=stamp,
                        day=day,
                    )
                )
        return sorted(result, key=lambda row: row["lastSeen"], reverse=True)

    def prune(self, reference, *, now=None):
        cutoff = int(time() if now is None else now) // DAY - RETENTION_DAYS + 1
        root = reference(ROOT)
        old = root.order_by_key().end_at(f"d{cutoff - 1}").get() or {}
        for key in old:
            if key.startswith("d") and key[1:].isdigit() and int(key[1:]) < cutoff:
                root.child(key).delete()

    def api_error(self, route, status):
        if 500 <= status < 600:
            code = API_CODES.get(route, "other_api")
            self.record("shared", "api", "ERROR", f"{code}_{status}")


diagnostics = Diagnostics()


class DiagnosticHandler(logging.Handler):
    def emit(self, record):
        # Python logger names are mapped through an allowlist; never call getMessage().
        service = MODULES.get(record.name)
        if service and record.levelno >= logging.WARNING:
            level = (
                "CRITICAL"
                if record.levelno >= logging.CRITICAL
                else "ERROR"
                if record.levelno >= logging.ERROR
                else "WARNING"
            )
            code = record.name.rsplit(".", 1)[-1]
            diagnostics.record("shared", service, level, code)
