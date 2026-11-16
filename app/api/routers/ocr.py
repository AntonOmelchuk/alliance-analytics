import logging

import requests
from fastapi import APIRouter, File, UploadFile

from app.schemas.ocr import OCRResponse
from app.services.ocr import parse_respawn_image

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/ocr", tags=["OCR"])


@router.post("/parse-respawn", response_model=OCRResponse)
async def parse_respawn(file: UploadFile = File(...)) -> dict:
    try:
        contents = await file.read()
        return parse_respawn_image(file, contents)
    except requests.exceptions.RequestException as exc:
        logger.exception("OCR API request failed")
        return {"status": "error", "message": f"OCR API request failed: {exc}"}
    except Exception as exc:
        logger.exception("OCR parse failed")
        return {"status": "error", "message": str(exc)}
