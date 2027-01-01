from datetime import UTC, date, datetime
from uuid import UUID

from firebase_admin import db

from app.schemas.loot_admin import LootHistory, LootHistoryRow, LootRecord, LootScope, ManualLootRequest
from app.services import loot


class RecordNotFound(Exception):
    pass


def scope_path(scope: LootScope) -> str:
    return loot.TEST_DRAW_PATH if scope == "test" else loot.DRAW_PATH


def history(
    scope: LootScope,
    mode: str,
    cp: str,
    start: date | None,
    end: date | None,
    offset: int,
    limit: int,
) -> LootHistory:
    records = db.reference(scope_path(scope)).get() or {}
    selected = []
    term = cp.strip().casefold()
    for record in records.values():
        if record.get("deleted"):
            continue
        parsed = LootRecord.model_validate(record)
        day = parsed.draw_date
        if (start and day < start) or (end and day > end):
            continue
        if mode != "all" and parsed.draw.mode != mode:
            continue
        if term and not any(term in name.casefold() for name in parsed.draw.participants):
            continue
        selected.append(parsed)
    selected.sort(key=lambda entry: (entry.draw_date, entry.saved_at, str(entry.draw.id)), reverse=True)
    counted = [record for record in selected if record.voided is None]
    parties = loot.aggregate_draws(
        {str(record.draw.id): record.model_dump(mode="json") for record in counted}
    )
    if term:
        parties = [party for party in parties if term in party.name.casefold()]
    return LootHistory(
        records=[
            LootHistoryRow(
                id=record.draw.id,
                mode=record.draw.mode,
                saved_at=record.saved_at,
                participants=len(record.draw.participants),
                lots=len(record.draw.lots),
                winners=list(dict.fromkeys(lot.winner for lot in record.draw.lots)),
                voided=record.voided is not None,
                manual=record.manual,
            )
            for record in selected[offset : offset + limit]
        ],
        parties=parties,
        total=len(selected),
        counted=len(counted),
        voided=len(selected) - len(counted),
        lots=sum(len(record.draw.lots) for record in counted),
        offset=offset,
        limit=limit,
    )


def detail(scope: LootScope, id: UUID) -> LootRecord:
    record = db.reference(f"{scope_path(scope)}/{id}").get()
    if not record or record.get("deleted"):
        raise RecordNotFound()
    return LootRecord.model_validate(record)


def void_draw(id: UUID, uid: str, reason: str) -> None:
    audit = {"at": datetime.now(UTC).isoformat(), "by": uid, "reason": reason}

    def void_once(current):
        if not current or current.get("deleted"):
            raise RecordNotFound()
        if current.get("voided"):
            return current
        LootRecord.model_validate(current)
        return {**current, "voided": audit}

    db.reference(f"{loot.DRAW_PATH}/{id}").transaction(void_once)


def delete_test(id: UUID, uid: str) -> None:
    # Keep only a tombstone so retrying a saved test ID cannot recreate the deleted result.
    tombstone = {"deleted": True, "deleted_at": datetime.now(UTC).isoformat(), "deleted_by": uid}

    def delete_once(current):
        if not current:
            raise RecordNotFound()
        if current.get("deleted"):
            return current
        LootRecord.model_validate(current)
        return tombstone

    db.reference(f"{loot.TEST_DRAW_PATH}/{id}").transaction(delete_once)


def save_manual(payload: ManualLootRequest, uid: str) -> None:
    """Restore a past distribution, with its actual date and audit trail."""
    draw = payload.draw.model_dump(mode="json", exclude_none=True)
    audit = {"draw_date": payload.draw_date.isoformat(), "reason": payload.reason}
    value = {
        "draw": draw,
        "manual": audit,
        "saved_at": datetime.now(UTC).isoformat(),
        "saved_by": uid,
    }
    key = str(payload.draw.id)

    def signature(lots):
        return sorted(
            (
                lot["winner"].strip().casefold(),
                tuple(sorted((item["name"].strip().casefold(), item["count"]) for item in lot["items"])),
                lot.get("description", "").strip().casefold(),
            )
            for lot in lots
        )

    def create_once(current):
        current = current or {}
        existing = current.get(key)
        if existing:
            if existing.get("draw") == draw and existing.get("manual") == audit:
                return current
            raise loot.DrawConflict()
        wanted = signature(draw["lots"])
        for other in current.values():
            if other.get("voided") or other.get("deleted"):
                continue
            parsed = LootRecord.model_validate(other)
            if parsed.draw_date == payload.draw_date and signature(
                parsed.draw.model_dump(mode="json")["lots"]
            ) == wanted:
                raise loot.DrawConflict()
        return {**current, key: value}

    db.reference(loot.DRAW_PATH).transaction(create_once)
