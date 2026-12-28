"""Server-side policy and pure weighted probabilities; no sheet assumptions."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from math import lcm
from secrets import randbelow

from firebase_admin import db

from app.schemas.loot_policy import LootPolicy, LootPolicyUpdate

POLICY_PATH = "loot_history/v1/policy"
DEFAULT_MINIMUM_PERCENT = 25


def read_policy() -> LootPolicy:
    value = db.reference(POLICY_PATH).get()
    if value is None:
        return LootPolicy(minimum_percent=DEFAULT_MINIMUM_PERCENT)
    # Invalid stored data is an error, not permission to fall back to a lower threshold.
    return LootPolicy(**LootPolicyUpdate.model_validate(value).model_dump())


def update_policy(payload: LootPolicyUpdate) -> LootPolicy:
    db.reference(POLICY_PATH).set(payload.model_dump())
    return LootPolicy(**payload.model_dump())


def completed_week(now: datetime) -> tuple[datetime, datetime]:
    """The most recent completed Tuesday 00:00 UTC to Tuesday 00:00 UTC period."""
    if now.tzinfo is None:
        raise ValueError("A timezone-aware timestamp is required")
    now = now.astimezone(UTC)
    end = datetime.combine(
        now.date() - timedelta(days=(now.weekday() - 1) % 7), time(0, 0), tzinfo=UTC
    )
    return end - timedelta(days=7), end


def minimum_points(possible: Decimal, minimum_percent: int) -> Decimal:
    """Round the leader-based minimum to a whole point, with halves rounded up."""
    if not possible.is_finite() or possible <= 0:
        raise ValueError("Valid maximum available DKP required")
    if not 0 <= minimum_percent <= 100:
        raise ValueError("Invalid threshold")
    return (possible * minimum_percent / 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def eligible_parties(
    points: Mapping[str, Decimal], possible: Decimal, minimum_percent: int
) -> dict[str, Decimal]:
    """Use the rounded minimum derived from the highest active CP weekly total."""
    minimum = minimum_points(possible, minimum_percent)
    if any(not value.is_finite() or value < 0 for value in points.values()):
        raise ValueError("Invalid weekly DKP")
    return {name: value for name, value in points.items() if value >= minimum}


def weighted_probabilities(points: Mapping[str, Decimal]) -> dict[str, Fraction]:
    """40% uniform + 60% proportional DKP, normalized within the remaining pool."""
    if not points:
        raise ValueError("No eligible participants")
    if any(not value.is_finite() or value < 0 for value in points.values()):
        raise ValueError("Invalid weekly DKP")
    total = sum(Fraction(value) for value in points.values())
    if not total:
        return {name: Fraction(1, len(points)) for name in points}
    base = Fraction(2, 5 * len(points))
    return {name: base + Fraction(3, 5) * Fraction(value) / total for name, value in points.items()}


def weighted_winner(points: Mapping[str, Decimal], draw=randbelow) -> str:
    """Sample exact rational probabilities using integer tickets and unbiased randomness."""
    probabilities = weighted_probabilities(points)
    denominator = lcm(*(value.denominator for value in probabilities.values()))
    ticket = draw(denominator)
    if not 0 <= ticket < denominator:
        raise ValueError("Random ticket out of range")
    for name, probability in probabilities.items():
        ticket -= probability.numerator * (denominator // probability.denominator)
        if ticket < 0:
            return name
    raise AssertionError("Probabilities must add to one")


@dataclass(frozen=True)
class WeightedRound:
    winner: str
    probabilities: dict[str, Fraction]


def weighted_rounds(
    points: Mapping[str, Decimal], lots: int, draw=randbelow
) -> list[WeightedRound]:
    """Keep the existing no-repeat round rule; recalculate chances after each winner."""
    if not points or lots < 1:
        raise ValueError("Participants and at least one lot are required")
    pool = dict(points)
    rounds = []
    for _ in range(lots):
        if not pool:
            pool = dict(points)
        probabilities = weighted_probabilities(pool)
        winner = weighted_winner(pool, draw)
        rounds.append(WeightedRound(winner, probabilities))
        del pool[winner]
    return rounds
