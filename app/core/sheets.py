import logging
import re
from urllib.parse import parse_qs, urlencode, urlparse

import pandas as pd

logger = logging.getLogger(__name__)

SPREADSHEET_PATH_RE = re.compile(r"^/spreadsheets/(?:u/\d+/)?d/([A-Za-z0-9_-]+)(?:/|$)")


def extract_spreadsheet_id(url: str) -> str:
    parsed = urlparse(url)
    match = SPREADSHEET_PATH_RE.match(parsed.path)
    if parsed.scheme == "https" and parsed.netloc.lower() == "docs.google.com" and match:
        return match.group(1)
    raise ValueError("Invalid Google Spreadsheet URL format.")


def spreadsheet_csv_url(url: str) -> str:
    spreadsheet_id = extract_spreadsheet_id(url)
    parsed = urlparse(url)
    query = {"format": "csv"}
    gid = (parse_qs(parsed.query).get("gid") or parse_qs(parsed.fragment).get("gid") or [""])[0]
    if gid.isascii() and gid.isdecimal():
        query["gid"] = gid
    return f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/export?{urlencode(query)}"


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
