from fastapi import APIRouter, HTTPException, Query

from app.schemas.ig_analytics import IGAnalyticsResponse
from app.services.ig_analytics import process_cp_analytics

router = APIRouter(prefix="/api/ig-analytics", tags=["Iron Gates CP Analytics"])


@router.get("/cp-stats", response_model=IGAnalyticsResponse)
def get_ig_cp_analytics(
    days: int | None = Query(None, description="Filter by number of days: 7, 30, etc."),
) -> dict:
    try:
        return {"status": "success", "data": process_cp_analytics(days_filter=days)}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
