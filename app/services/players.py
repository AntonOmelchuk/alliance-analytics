import csv
import logging
from io import StringIO
from itertools import islice

import httpx
from fastapi import HTTPException, status
from firebase_admin import db

from app.core.sheets import spreadsheet_csv_url
from app.services.alliance_roster import get_alliance_parties

logger = logging.getLogger(__name__)


def get_cp_directory() -> dict[str, str | dict]:
    records = db.reference("cp_list").get()
    if isinstance(records, list):
        records = {str(index): record for index, record in enumerate(records)}
    if not isinstance(records, dict):
        return {}

    return {
        name: record
        for name, record in records.items()
        if name.strip() and isinstance(record, (str, dict))
    }


def get_registered_cp_names() -> list[str]:
    parties = get_alliance_parties()
    if parties:
        return [party.name for party in parties]
    return sorted(get_cp_directory(), key=str.casefold)


def get_cp_players(cp: str) -> list[str]:
    directory = get_cp_directory()
    record = directory.get(cp)
    if record is None:
        key = cp.strip().casefold()
        record = next((v for k, v in directory.items() if k.strip().casefold() == key), None)
    url = record.get("url") if isinstance(record, dict) else record
    if not isinstance(url, str) or not url.strip():
        return []

    try:
        csv_url = spreadsheet_csv_url(url.strip())
    except ValueError:
        logger.warning("Invalid Google Sheets link in CP directory for %r", cp)
        return []

    try:
        response = httpx.get(csv_url, follow_redirects=True, timeout=10)
        response.raise_for_status()
        if "text/html" in response.headers.get("content-type", ""):
            raise ValueError("Roster export returned HTML.")

        rows = csv.reader(StringIO(response.text.lstrip("\ufeff")), strict=True)
        names = next(islice(rows, 2, 3), ())[5:]
    except (httpx.HTTPError, csv.Error, ValueError) as exc:
        logger.warning("Unable to read CP roster for %r: %s", cp, type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The CP roster could not be read from Google Sheets.",
        ) from exc

    return list(
        dict.fromkeys(
            name
            for value in names
            if (name := value.strip()) and name.casefold() not in {"nan", "none", "null"}
        )
    )
