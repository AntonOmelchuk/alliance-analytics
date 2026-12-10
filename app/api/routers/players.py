from fastapi import APIRouter, Query

from app.services.players import get_cp_players

router = APIRouter(prefix="/api", tags=["CP Roster"])


@router.get("/cp-players", response_model=list[str])
def fetch_cp_players(cp: str = Query(..., min_length=1, max_length=128)) -> list[str]:
    return get_cp_players(cp)
