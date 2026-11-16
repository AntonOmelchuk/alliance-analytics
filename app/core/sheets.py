import logging
import re

import pandas as pd

logger = logging.getLogger(__name__)

SPREADSHEET_ID_RE = re.compile(r"/d/([a-zA-Z0-9-_]+)")


def extract_spreadsheet_id(url: str) -> str:
    match = SPREADSHEET_ID_RE.search(url)
    if match:
        return match.group(1)
    raise ValueError("Invalid Google Spreadsheet URL format.")


def spreadsheet_csv_url(url: str) -> str:
    spreadsheet_id = extract_spreadsheet_id(url)
    return f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/export?format=csv"


def fetch_csv(url: str | None, *, header: int | None = None) -> pd.DataFrame:
    if not url:
        logger.error("CSV URL is not configured")
        return pd.DataFrame()

    try:
        return pd.read_csv(url, header=header)
    except Exception:
        logger.exception("Failed to fetch CSV from %s", url)
        return pd.DataFrame()


def parse_numeric(value: object, default: float = 0.0) -> float:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return default
    try:
        cleaned = str(value).replace(" ", "").replace(",", ".")
        return float(cleaned)
    except (ValueError, TypeError):
        return default
