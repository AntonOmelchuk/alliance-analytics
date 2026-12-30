"""Opt-in operator recovery, using the existing audited idempotent manual-save contract."""
import logging
import os

logger = logging.getLogger(__name__)


def restore_if_requested():
    payload = os.environ.get("RESPAWN_LOOT_RESTORE_ONCE")
    if not payload:
        return
    from firebase_admin import get_app

    from app.core.respawn_mcp import check_project
    from app.schemas.loot_admin import ManualLootRequest
    from app.services import loot_admin

    try:
        app = get_app()
        check_project(app.project_id, app.options.get("databaseURL"))
        request = ManualLootRequest.model_validate_json(payload)
        loot_admin.save_manual(request, "operator:render-manual-recovery")
        restored = loot_admin.detail("official", request.draw.id)
        if restored.draw.model_dump() != request.draw.model_dump():
            raise RuntimeError("RESTORE mismatch")
        logger.info("Operator loot restoration verified: %s, %d participants, %d lots",
                    request.draw.id, len(request.draw.participants), len(request.draw.lots))
    except Exception as exc:
        logger.warning("Operator loot restoration failed: %s", type(exc).__name__)
