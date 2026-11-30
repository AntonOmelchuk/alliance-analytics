import re
from datetime import UTC, datetime

import requests
from fastapi import UploadFile

from app.core.config import settings

EVENT_MAPPING = {
    "queen ant": "Queen Ant",
    "queenant": "Queen Ant",
    "core": "Core",
    "orfen": "Orfen",
    "zaken": "Zaken",
    "frintezza": "Frintezza",
    "antharas": "Antharas",
    "valakas": "Valakas",
    "baium": "Baium",
    "devastated castle": "CH Devastated Castle",
    "rainbow spring": "CH Rainbow Spring Chateau",
    "fortress of the dead": "CH Fortress of the Dead",
    "bandit stronghold": "CH Bandit Stronghold",
    "wild beast": "CH Wild Beast Reserve",
    "fortress of resistance": "CH Fortress of Resistance",
    "gludio": "Siege Gludio",
    "dion": "Siege Dion",
    "giran": "Siege Giran",
    "oren": "Siege Oren",
    "aden": "Siege Aden",
    "innadril": "Siege Innadril",
    "goddard": "Siege Goddard",
    "rune": "Siege Rune",
    "schuttgart": "Siege Schuttgart",
}

EPIC_REGEX = re.compile(r"(\d{1,2})[.s/-](\d{1,2})[.s/-](\d{2,4})\s+(\d{1,2})[:;.s](\d{2})")
SIEGE_CH_REGEX = re.compile(r"(\d{1,2})[:;.s](\d{2})\s+(\d{1,2})[.s/-](\d{1,2})[.s/-](\d{2,4})")


def parse_respawn_image(file: UploadFile, contents: bytes) -> dict:
    response = requests.post(
        "https://api.ocr.space/parse/image",
        files={"file": (file.filename, contents, file.content_type)},
        data={
            "apikey": settings.ocr_space_api_key,
            "language": "eng",
            "isTable": True,
            "scale": True,
            "OCREngine": "2",
        },
        timeout=15,
    )
    result_json = response.json()

    if result_json.get("IsErroredOnProcessing"):
        error_msg = result_json.get("ErrorMessage", ["OCR Processing error"])[0]
        return {"status": "error", "message": error_msg}

    parsed_results_data = result_json.get("ParsedResults", [])
    if not parsed_results_data:
        return {"status": "success", "data": []}

    ocr_text = parsed_results_data[0].get("ParsedText", "")
    lines = [line.strip() for line in ocr_text.split("\r\n") if line.strip()]
    parsed_results: list[dict] = []

    for i, line in enumerate(lines):
        clean_line = line.lower()
        matched_db_key = next(
            (db_key for keyword, db_key in EVENT_MAPPING.items() if keyword in clean_line),
            None,
        )
        if not matched_db_key:
            continue

        context_window = " ".join(lines[i : min(i + 3, len(lines))]).lower()
        dt = _extract_datetime(context_window)
        if not dt:
            continue

        if any(result["dbKey"] == matched_db_key for result in parsed_results):
            continue

        parsed_results.append(
            {
                "dbKey": matched_db_key,
                "eventName": matched_db_key,
                "timestampSeconds": int(dt.timestamp()),
                "formattedUtc": dt.strftime("%Y-%m-%d %H:%M UTC"),
                "utcInputString": dt.strftime("%Y-%m-%dT%H:%M"),
            }
        )

    return {"status": "success", "data": parsed_results}


def _extract_datetime(context_window: str) -> datetime | None:
    epic_match = EPIC_REGEX.search(context_window)
    if epic_match:
        day, month, year, hours, minutes = map(int, epic_match.groups())
        if year < 100:
            year += 2000
        return datetime(year, month, day, hours, minutes, tzinfo=UTC)

    siege_match = SIEGE_CH_REGEX.search(context_window)
    if siege_match:
        hours, minutes, day, month, year = map(int, siege_match.groups())
        if year < 100:
            year += 2000
        return datetime(year, month, day, hours, minutes, tzinfo=UTC)

    return None
