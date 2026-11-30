import logging

import pandas as pd
from fastapi import HTTPException, status
from firebase_admin import db

from app.core.sheets import extract_spreadsheet_id

logger = logging.getLogger(__name__)


def resolve_cp_sheet_url(cp: str) -> str:
    sheet_url = db.reference(f"cp_list/{cp}").get()
    if not sheet_url:
        all_cps = db.reference("cp_list").get() or {}
        if isinstance(all_cps, dict) and cp in all_cps:
            sheet_data = all_cps[cp]
            sheet_url = sheet_data.get("url") if isinstance(sheet_data, dict) else sheet_data

    if not sheet_url or not isinstance(sheet_url, str):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Spreadsheet URL for CP '{cp}' not found in Firebase database.",
        )
    return sheet_url


def get_cp_players(cp: str) -> list[str]:
    sheet_url = resolve_cp_sheet_url(cp)
    try:
        spreadsheet_id = extract_spreadsheet_id(sheet_url)
        csv_url = f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/export?format=csv"
        df = pd.read_csv(csv_url, header=None)
        if len(df) < 3 or df.shape[1] < 6:
            return []

        players: list[str] = []
        for val in df.iloc[2, 5:].dropna().tolist():
            cleaned_val = str(val).strip()
            if cleaned_val and cleaned_val.lower() not in {"nan", "none", "null", ""}:
                players.append(cleaned_val)
        return players
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Failed to parse Google Sheet for CP '%s'", cp)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to parse players from Google Sheet: {exc}",
        ) from exc
