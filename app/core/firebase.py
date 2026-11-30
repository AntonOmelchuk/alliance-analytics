import logging

import firebase_admin
from firebase_admin import credentials

from app.core.config import settings

logger = logging.getLogger(__name__)


def init_firebase() -> None:
    if firebase_admin._apps:
        return

    cred = credentials.Certificate(settings.firebase_credentials_path)
    options: dict[str, str] = {}
    if settings.firebase_database_url:
        options["databaseURL"] = settings.firebase_database_url

    firebase_admin.initialize_app(cred, options)
    logger.info("Firebase Admin initialized")
