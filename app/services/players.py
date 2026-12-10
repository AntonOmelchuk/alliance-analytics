import csv
import logging
from io import StringIO
from itertools import islice

import httpx
from fastapi import HTTPException, status
from firebase_admin import db

from app.core.sheets import spreadsheet_csv_url

logger = logging.getLogger(__name__)


def get_cp_roster_urls() -> dict[str, str]:
    records = db.reference("cp_list").get()
    if isinstance(records, list):
        records = {str(index): record for index, record in enumerate(records)}
    if not isinstance(records, dict):
        return {}

    urls = {}
    for name, record in records.items():
        url = record.get("url") if isinstance(record, dict) else record
        if not isinstance(url, str):
            continue
        try:
            urls[name] = spreadsheet_csv_url(url.strip())
        except ValueError:
            logger.warning("Invalid Google Sheets link in CP directory for %r", name)
    return urls


def get_registered_cp_names() -> list[str]:
    return sorted(get_cp_roster_urls(), key=str.casefold)


def get_cp_players(cp: str) -> list[str]:
    csv_url = get_cp_roster_urls().get(cp)
    if not csv_url:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No roster is configured for this CP.",
        )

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
