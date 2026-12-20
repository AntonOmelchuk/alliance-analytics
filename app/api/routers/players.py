from fastapi import APIRouter, HTTPException, Query

from app.services.alliance_roster import Party, get_alliance_parties
from app.services.players import get_cp_players

router = APIRouter(prefix="/api", tags=["CP Roster"])


@router.get("/cp-players", response_model=list[str])
def fetch_cp_players(cp: str = Query(..., min_length=1, max_length=128)) -> list[str]:
    return get_cp_players(cp)


@router.get("/alliance/parties")
def list_alliance_parties() -> list[Party]:
    parties = get_alliance_parties()
    if not parties:
        raise HTTPException(status_code=503, detail="Alliance roster unavailable.")
    return parties
