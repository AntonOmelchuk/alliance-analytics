import hashlib
import logging
from datetime import UTC, datetime
from uuid import UUID, uuid4

from firebase_admin import db, exceptions

from app.schemas.loot import LootDraw, LootLot, WeightedRollRequest, WeightedSelection
from app.schemas.loot_weighted import RoundChance, WeeklyParty, WeightedPreview, WeightedSnapshot
from app.services import loot, loot_policy, weekly_loot_points

PENDING_PATH = "loot_history/v1/pending"
TEST_PENDING_PATH = "loot_history/v1/test_pending"
logger = logging.getLogger(__name__)


class PreviewChanged(Exception):
    pass


class PendingUnavailable(Exception):
    pass


def preview(*, refresh: bool = False) -> WeightedPreview:
    start, end, active, points, reference, events = weekly_loot_points.weekly_points(
        refresh=refresh
    )
    policy = loot_policy.read_policy()
    eligible = loot_policy.eligible_parties(points, reference, policy.minimum_percent)
    result = WeightedPreview(
        week_start=start,
        week_end=end,
        events=events,
        reference_points=reference,
        minimum_points=loot_policy.minimum_points(reference, policy.minimum_percent),
        policy=policy,
        parties=[
            WeeklyParty(name=name, points=points.get(key), eligible=key in eligible)
            for key, name in sorted(active.items())
        ],
        snapshot_id="",
    )
    result.snapshot_id = hashlib.sha256(result.model_dump_json().encode()).hexdigest()
    return result


def selected_points(request: WeightedSelection):
    current = preview()
    if request.snapshot_id != current.snapshot_id:
        raise PreviewChanged()
    eligible = {party.name.lower(): party for party in current.parties if party.eligible}
    keys = [name.lower() for name in request.participants]
    if len(set(keys)) != len(keys) or any(key not in eligible for key in keys):
        raise ValueError("All selected CPs must be eligible")
    parties = [eligible[key] for key in keys]
    points = {party.name: party.points for party in parties}
    return current, parties, points


def queue(request: WeightedSelection) -> list[str]:
    _, _, points = selected_points(request)
    return [round_.winner for round_ in loot_policy.weighted_rounds(points, len(points))]


def roll(request: WeightedRollRequest, uid: str | None, *, test: bool = False) -> LootDraw:
    current, parties, points = selected_points(request)
    rounds = loot_policy.weighted_rounds(points, len(request.lots))
    draw = LootDraw(
        id=uuid4(),
        mode="weighted",
        participants=list(points),
        lots=[
            LootLot(**lot.model_dump(), winner=round_.winner)
            for lot, round_ in zip(request.lots, rounds, strict=True)
        ],
        weighted=WeightedSnapshot(
            week_start=current.week_start,
            week_end=current.week_end,
            reference_points=current.reference_points,
            minimum_points=current.minimum_points,
            policy=current.policy,
            parties=parties,
            rounds=[
                [
                    RoundChance(name=name, chance=float(chance))
                    for name, chance in round_.probabilities.items()
                ]
                for round_ in rounds
            ],
        ),
    )
    # An authorized roll replaces the user's previous unsaved draft. No history
    # counters change until Save results; guests never write drafts.
    if uid is not None:
        path = TEST_PENDING_PATH if test else PENDING_PATH
        db.reference(f"{path}/{uid}").set(draw.model_dump(mode="json", exclude_none=True))
    return draw


def save_prepared(id: UUID, uid: str, *, test: bool = False) -> None:
    pending_path = TEST_PENDING_PATH if test else PENDING_PATH
    pending_ref = db.reference(f"{pending_path}/{uid}")
    pending = pending_ref.get()

    def create_once(current):
        if current is not None:
            if current.get("deleted"):
                raise loot.DrawConflict()
            if current.get("saved_by") == uid and current.get("draw", {}).get("mode") == "weighted":
                return current
            raise loot.DrawConflict()
        if not pending or pending.get("id") != str(id):
            raise PendingUnavailable()
        draw = LootDraw.model_validate(pending)
        if draw.mode != "weighted":
            raise PendingUnavailable()
        return {
            "draw": draw.model_dump(mode="json", exclude_none=True),
            "saved_at": datetime.now(UTC).isoformat(),
            "saved_by": uid,
        }

    draw_path = loot.TEST_DRAW_PATH if test else loot.DRAW_PATH
    db.reference(f"{draw_path}/{id}").transaction(create_once)
    if test and pending and pending.get("id") == str(id):
        # Firebase's conditional set rejects None. Replace the consumed payload
        # with a small marker, without overwriting a concurrent newer draft.
        def clear_saved(current):
            if current is None or current.get("id") == str(id):
                return {"saved_id": str(id)}
            return current

        try:
            pending_ref.transaction(clear_saved)
        except exceptions.FirebaseError:
            # History is already committed. A temporary cleanup failure must
            # not report a failed save; a retry/new roll can clear the draft.
            logger.warning("Saved test loot draw; pending cleanup failed", exc_info=True)
