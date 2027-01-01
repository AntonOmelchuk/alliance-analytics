from fastapi import APIRouter, HTTPException, Query

from app.services.alliance_roster import Party
from app.services.party_activity import PartyActivity, get_party_activity
from app.services.players import get_cp_players, get_roster

router = APIRouter(prefix="/api", tags=["CP Roster"])


@router.get("/cp-players", response_model=list[str])
def fetch_cp_players(cp: str = Query(..., min_length=1, max_length=128)) -> list[str]:
    return get_cp_players(cp)


@router.get("/alliance/parties")
def list_alliance_parties() -> list[Party]:
    parties = get_roster()
    if not parties:
        raise HTTPException(status_code=503, detail="Alliance roster unavailable.")
    return parties


@router.get("/cp-activity")
def cp_activity(cp: str = Query(..., min_length=1, max_length=128)) -> PartyActivity:
    return get_party_activity(cp)
