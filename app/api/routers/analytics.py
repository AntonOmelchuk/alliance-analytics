from fastapi import APIRouter

from app.core.serialization import convert_types
from app.schemas.analytics import (
    CPRecord,
    EpicResponse,
    ParetoResponse,
    SummaryCardsResponse,
    TimelineResponse,
)
from app.services.data_processor import (
    analyze_clan_data,
    get_clan_timeline_data,
    get_cp_list,
    get_data_from_csv,
    get_epic_data,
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
        "summary": get_summary_cards_data(data["timeline"]),
    }


@router.get("/epics", response_model=EpicResponse)
def get_epics() -> dict:
    return {"status": "success", "data": convert_types(get_epic_data())}


@router.get("/summary", response_model=SummaryCardsResponse)
def get_summary() -> dict:
    timeline_res = get_clan_timeline_data()
    summary_data = get_summary_cards_data(timeline_res.get("timeline", []))
    return {"status": "success", "data": summary_data}
