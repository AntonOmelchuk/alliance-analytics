from fastapi import APIRouter, HTTPException

from app.schemas.gvg import GvgRosterResponse
from app.services.gvg_setup import get_gvg_setup_roster

router = APIRouter(prefix="/api/gvg-setup", tags=["GvG Setup"])


@router.get("/roster", response_model=GvgRosterResponse)
def get_gvg_roster() -> dict:
    try:
        return get_gvg_setup_roster()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
