from fastapi import APIRouter, HTTPException, Query, status

from app.services.players import get_cp_players

router = APIRouter(prefix="/api", tags=["CP Roster"])


@router.get("/cp-players", response_model=list[str])
async def fetch_cp_players(cp: str = Query(..., min_length=1)) -> list[str]:
    if not cp:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CP name parameter is required.",
        )
    return get_cp_players(cp)
