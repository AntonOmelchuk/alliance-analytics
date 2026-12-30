from datetime import UTC, datetime

from firebase_admin import db

from app.schemas.loot import LootDraw, LootPartyStats, ManualLootDraw

DRAW_PATH = "loot_history/v1/draws"
TEST_DRAW_PATH = "loot_history/v1/test_draws"


class DrawConflict(Exception):
    pass


def save_draw(
    draw: LootDraw, uid: str, official_names: set[str] | None, *, test: bool = False
) -> None:
    """Store the immutable draw once; retries and simultaneous submits cannot double-count."""
    payload = draw.model_dump(mode="json", exclude_none=True)
    value = {
        "draw": payload,
        "saved_at": datetime.now(UTC).isoformat(),
        "saved_by": uid,
    }

    def create_once(current):
        if current is not None:
            if current.get("deleted"):
                raise DrawConflict()
            if (
                LootDraw.model_validate(current["draw"]).model_dump(mode="json", exclude_none=True)
                != payload
            ):
                raise DrawConflict()
            return current
        if official_names is None:
            raise ValueError("Roster unavailable")
        if not {name.lower() for name in draw.participants} <= official_names:
            raise ValueError("Non-active CP in draw")
        return value

    path = TEST_DRAW_PATH if test else DRAW_PATH
    db.reference(f"{path}/{draw.id}").transaction(create_once)


def aggregate_draws(records: dict | None) -> list[LootPartyStats]:
    """One participation and at most one win per CP per saved distribution."""
    totals: dict[str, LootPartyStats] = {}
    for record in (records or {}).values():
        if record.get("voided") or record.get("deleted"):
            continue
        model = ManualLootDraw if record.get("manual") else LootDraw
        draw = model.model_validate(record["draw"])
        winners = {lot.winner.lower() for lot in draw.lots}
        for name in draw.participants:
            key = name.lower()
            if key not in totals:
                totals[key] = LootPartyStats(name=name, played=0, won=0)
            totals[key].played += 1
            totals[key].won += int(key in winners)
    return sorted(totals.values(), key=lambda row: row.name.lower())


def read_stats() -> list[LootPartyStats]:
    return aggregate_draws(db.reference(DRAW_PATH).get())
