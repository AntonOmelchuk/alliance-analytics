import csv
import logging
from io import StringIO
from threading import Lock
from time import monotonic
from typing import Literal

import httpx
from pydantic import BaseModel

from app.core.config import settings

logger = logging.getLogger(__name__)


class Party(BaseModel):
    name: str
    manual: bool = False
    leader: str
    clan: str
    party_class: str
    status: Literal["active", "seasonal"]


def parse_parties(text: str) -> list[Party]:
    rows = csv.DictReader(StringIO(text.lstrip("\ufeff")), strict=True)
    rows.fieldnames = [key.strip().casefold() for key in rows.fieldnames or []]
    if not {"cp name", "cp leader", "clan", "ally status", "cp class"} <= set(rows.fieldnames):
        raise ValueError("Unexpected alliance roster headers")
    parties: dict[str, Party] = {}
    for row in rows:
        name = (row["cp name"] or "").strip()
        status = (row["ally status"] or "").strip().casefold()
        if not name or status not in {"active", "seasonal"}:
            continue
        if len(name) > 128 or any(c in name for c in ".#$[]/") or not name.isprintable():
            continue
        key = name.casefold()
        if key in parties and parties[key].status == "active":
            continue
        parties[key] = Party(
            name=name,
            status=status,
            leader=(row["cp leader"] or "").strip(),
            clan=(row["clan"] or "").strip(),
            party_class=(row["cp class"] or "").strip(),
        )
    if not any(p.status == "active" for p in parties.values()):
        raise ValueError("Missing active parties")
    return sorted(parties.values(), key=lambda party: party.name.casefold())


_lock = Lock()
_parties: list[Party] = []
_expires = 0.0


def get_alliance_parties() -> list[Party]:
    """Share a short cache between profile and clan requests within each worker."""
    global _parties, _expires
    with _lock:
        if monotonic() < _expires:
            return _parties
        try:
            response = httpx.get(settings.alliance_roster_csv_url, follow_redirects=True, timeout=8)
            response.raise_for_status()
            _parties = parse_parties(response.text)
            _expires = monotonic() + 300
        except (httpx.HTTPError, csv.Error, ValueError) as exc:
            logger.warning("Cannot load alliance roster: %s", type(exc).__name__)
            _parties = []
            _expires = monotonic() + 30
        return _parties
