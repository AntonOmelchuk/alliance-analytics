import csv
import logging
from io import StringIO
from itertools import islice

import httpx
from fastapi import HTTPException, status
from firebase_admin import db

from app.core.sheets import extract_spreadsheet_id, spreadsheet_csv_url
from app.services.alliance_roster import Party, get_alliance_parties
from app.services.ig_analytics import DRIVER_COLUMN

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


def combined_parties(sheet: list[Party], directory: dict[str, str | dict]) -> list[Party]:
    parties = {party.name.casefold(): party for party in sheet}
    for name, record in directory.items():
        details = record.get("manualRoster") if isinstance(record, dict) else None
        key = name.strip().casefold()
        if not isinstance(details, dict) or key in parties or not key:
            continue
        status = details.get("status")
        if status not in ("active", "seasonal"):
            continue
        # Keep private directory fields (in particular the nickname sheet URL) out of the API.
        fields = {
            field: value.strip()[:128] if isinstance(value := details.get(field), str) else ""
            for field in ("clan", "leader", "party_class")
        }
        parties[key] = Party(name=name.strip(), status=status, manual=True, **fields)
    return sorted(parties.values(), key=lambda party: party.name.casefold())


def get_roster() -> list[Party]:
    sheet = get_alliance_parties()
    if not sheet:
        # A partial list must never be mistaken for the full roster in loot draws.
        return []
    try:
        directory = get_cp_directory()
    except Exception:
        logger.exception("Cannot load manual parties, using the alliance sheet")
        return sheet
    return combined_parties(sheet, directory)


def get_registered_cp_names() -> list[str]:
    parties = get_roster()
    if parties:
        return [party.name for party in parties]
    return sorted(get_cp_directory(), key=str.casefold)


def cp_csv_url(cp: str) -> str | None:
    directory = get_cp_directory()
    record = directory.get(cp)
    if record is None:
        key = cp.strip().casefold()
        record = next((v for k, v in directory.items() if k.strip().casefold() == key), None)
    url = record.get("url") if isinstance(record, dict) else record
    if not isinstance(url, str) or not url.strip():
        return None
    try:
        return spreadsheet_csv_url(url.strip())
    except ValueError:
        logger.warning("Invalid Google Sheets link in CP directory for %r", cp)
        return None


def read_cp_rows(csv_url: str, cp: str, *, limit: int | None = None) -> list[list[str]]:
    try:
        response = httpx.get(csv_url, follow_redirects=True, timeout=10)
        response.raise_for_status()
        if "text/html" in response.headers.get("content-type", ""):
            raise ValueError("Roster export returned HTML.")

        rows = csv.reader(StringIO(response.text.lstrip("\ufeff")), strict=True)
        return list(islice(rows, limit))
    except (httpx.HTTPError, csv.Error, ValueError) as exc:
        logger.warning("Unable to read CP roster for %r: %s", cp, type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The CP roster could not be read from Google Sheets.",
        ) from exc


def named_activity_url(csv_url: str) -> str:
    sheet_id = extract_spreadsheet_id(csv_url)
    return (
        f"https://docs.google.com/spreadsheets/d/{sheet_id}/gviz/tq"
        "?tqx=out:csv&sheet=AllyActivity&headers=1"
    )


def activity_header(rows: list[list[str]]) -> int | None:
    for index, row in enumerate(rows[:5]):
        if len(row) <= 5:
            continue
        action, day, window, points = (value.strip().casefold() for value in row[:4])
        # Some copies of the AllyActivity template have a blank action header.
        # Require the other template labels to avoid treating an unrelated row as a roster.
        missing_action_header = not action and window == "window" and points == "points / activity"
        valid_action_header = action in {"ally action", "action", "event"}
        if day == "date" and (valid_action_header or missing_action_header):
            return index
    return None


def member_columns(header: list[str]) -> list[tuple[str, int]]:
    columns: dict[str, tuple[str, int]] = {}
    for i, value in enumerate(header[5:], 5):
        name = value.strip()
        key = name.casefold()
        if DRIVER_COLUMN.fullmatch(name) or key == "sum of inactive":
            break
        if key not in {"", "nan", "none", "null"}:
            columns.setdefault(key, (name, i))
    return list(columns.values())


def get_cp_players(cp: str) -> list[str]:
    url = cp_csv_url(cp)
    if not url:
        return []
    rows = read_cp_rows(url, cp, limit=3)
    # Share links usually open CP Control Panel. Its third row holds totals, not nicknames.
    if rows and len(rows[0]) > 1 and rows[0][1].strip().casefold() == "character name":
        rows = read_cp_rows(named_activity_url(url), cp, limit=3)
        if activity_header(rows) is None:
            return []
    index = activity_header(rows)
    if index is not None:
        return [name for name, _ in member_columns(rows[index])]
    names = rows[2][5:] if len(rows) >= 3 else []
    return list(
        dict.fromkeys(
            name
            for value in names
            if (name := value.strip()) and name.casefold() not in {"nan", "none", "null"}
        )
    )
