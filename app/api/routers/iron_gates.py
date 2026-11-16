from fastapi import APIRouter

from app.schemas.dashboard import DashboardDataResponse, IronGatesMembersResponse
from app.services.iron_gates import get_dashboard_data, get_irongates_members

router = APIRouter(tags=["Iron Gates Dashboard"])


@router.get("/api/irongates-members", response_model=IronGatesMembersResponse)
def irongates_members() -> dict:
    return get_irongates_members()


@router.get("/api/dashboard", response_model=DashboardDataResponse)
def get_dashboard() -> dict:
    result = get_dashboard_data()
    if not result.get("success", False):
        return {"status": "error", "data": {}}
    return {"status": "success", "data": result.get("data", {})}
