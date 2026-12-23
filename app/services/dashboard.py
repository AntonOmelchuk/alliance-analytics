"""Public dashboard snapshots. Each worker keeps a single copy per dashboard."""

import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from time import monotonic, time

from app.core.config import settings
from app.schemas.analytics import AllianceDashboardData, EpicData
from app.services import data_processor as data

logger = logging.getLogger(__name__)

FRESH_SECONDS = 300
RETRY_SECONDS = 30
MAX_AGE_SECONDS = 24 * 60 * 60
ACTIVE_SECONDS = 15 * 60
WARM_CHECK_SECONDS = 30


class SnapshotUnavailable(Exception):
    pass


class DashboardCache:
    def __init__(self, loader: Callable):
        self._load = loader
        self._lock = Lock()
        self._value = None
        self._saved = 0.0
        self._updated_at = 0
        self._retry_at = 0.0
        self._last_view = None

    def warm(self) -> None:
        """Prime once after boot, then refresh only dashboards with recent viewers."""
        if self._last_view is None:
            if self._value is not None or self._retry_at:
                return
        elif monotonic() - self._last_view >= ACTIVE_SECONDS:
            return
        try:
            self._read(FRESH_SECONDS - WARM_CHECK_SECONDS)
        except SnapshotUnavailable:
            # The failed read has already been logged and put on cooldown.
            pass

    def get(self, refresh: bool = False) -> dict:
        self._last_view = monotonic()
        return self._read(RETRY_SECONDS if refresh else FRESH_SECONDS)

    def _read(self, ttl: int) -> dict:
        # FastAPI runs these synchronous routes in a thread pool. Recheck age
        # inside the lock so concurrent misses only read the upstream data once.
        with self._lock:
            now = monotonic()
            expired = self._value is None or now - self._saved >= ttl or self._retry_at > 0
            if expired and now >= self._retry_at:
                try:
                    value = self._load()
                except Exception:
                    logger.warning("Cannot refresh dashboard snapshot", exc_info=True)
                    self._retry_at = monotonic() + RETRY_SECONDS
                else:
                    self._value = value
                    self._saved = monotonic()
                    self._updated_at = int(time())
                    self._retry_at = 0

            if self._value is None or monotonic() - self._saved >= MAX_AGE_SECONDS:
                raise SnapshotUnavailable

            return {
                "data": self._value,
                "updated_at": self._updated_at,
                "stale": bool(self._retry_at),
            }


def load_points() -> AllianceDashboardData:
    # The overview and the history must use the same exclusions. Fetch all
    # four independent inputs in parallel, once per successful snapshot.
    with ThreadPoolExecutor(max_workers=3) as pool:
        ignored = pool.submit(data.get_cp_ignore_list, strict=True)
        inactive = pool.submit(data.get_inactive_cp_list, strict=True)
        overview = pool.submit(data.read_dashboard_csv, settings.sheet_csv_url)
        history = data.read_dashboard_csv(settings.time_series_csv_url, header=None)
        exclusions = ignored.result() | inactive.result()
        stats = data.analyze_clan_data(overview.result(), exclusions)

    timeline = data.get_clan_timeline_data(history, exclusions)
    if not stats["pareto"] or not timeline["timeline"]:
        raise ValueError("Missing DKP or attendance data")

    return AllianceDashboardData(
        stats=stats,
        timeline=timeline,
        summary=data.get_summary_cards_data(timeline["timeline"]),
    )


def load_epics() -> EpicData:
    epics = data.get_epic_data()
    if not epics["all_farmed_epics"]:
        raise ValueError("Missing epic history")
    return EpicData.model_validate(epics)


points = DashboardCache(load_points)
epics = DashboardCache(load_epics)
