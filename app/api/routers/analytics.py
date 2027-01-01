from fastapi import APIRouter, HTTPException

from app.core.serialization import convert_types
from app.schemas.analytics import (
    AllianceDashboardResponse,
    CPRecord,
    EpicBadgeCountResponse,
    EpicResponse,
    ParetoResponse,
    SummaryCardsResponse,
    TimelineResponse,
)
from app.services import dashboard
from app.services.epic_badges import epic_badge_count
from app.services.data_processor import (
    analyze_clan_data,
    get_clan_timeline_data,
    get_cp_list,
    get_data_from_csv,
    get_summary_cards_data,
)

router = APIRouter(prefix="/api", tags=["Alliance Analytics"])


@router.get("/cp-list", response_model=list[CPRecord])
async def get_parties() -> list[dict]:
    return get_cp_list() or []


@router.get("/cp-stats", response_model=ParetoResponse)
def get_cp_stats() -> dict:
    stats = analyze_clan_data(get_data_from_csv())
    return {"status": "success", "data": convert_types(stats)}


@router.get("/timeline", response_model=TimelineResponse)
def get_timeline() -> dict:
    data = get_clan_timeline_data()
    return {
        "status": "success",
        "data": convert_types(data),
        "summary": get_summary_cards_data(data),
    }


def _snapshot(cache: dashboard.DashboardCache, refresh: bool) -> dict:
    try:
        return cache.get(refresh)
    except dashboard.SnapshotUnavailable as exc:
        raise HTTPException(
            status_code=503,
            detail="Statistics temporarily unavailable",
            headers={"Retry-After": str(dashboard.RETRY_SECONDS)},
        ) from exc


@router.get("/alliance-stats", response_model=AllianceDashboardResponse)
def get_alliance_stats(refresh: bool = False) -> dict:
    return _snapshot(dashboard.points, refresh)


@router.get("/epics", response_model=EpicResponse)
def get_epics(refresh: bool = False) -> dict:
    return _snapshot(dashboard.epics, refresh)


@router.get("/epics/badge-count", response_model=EpicBadgeCountResponse)
def get_epic_badge_count() -> dict:
    return epic_badge_count(_snapshot(dashboard.epics, False))


@router.get("/summary", response_model=SummaryCardsResponse)
def get_summary() -> dict:
    timeline_res = get_clan_timeline_data()
    summary_data = get_summary_cards_data(timeline_res)
    return {"status": "success", "data": summary_data}

