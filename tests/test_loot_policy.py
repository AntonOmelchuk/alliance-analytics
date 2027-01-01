from datetime import UTC, datetime
from decimal import Decimal
from fractions import Fraction
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routers import loot_policy as routes
from app.core import discord_auth
from app.services import loot_policy as policy


def test_week_cutoff():
    start, end = policy.completed_week(datetime(2026, 12, 28, 23, 59, tzinfo=UTC))
    assert start == datetime(2026, 12, 15, tzinfo=UTC)
    assert end == datetime(2026, 12, 22, tzinfo=UTC)
    start, end = policy.completed_week(datetime(2026, 12, 29, tzinfo=UTC))
    assert start == datetime(2026, 12, 22, tzinfo=UTC)
    assert end == datetime(2026, 12, 29, tzinfo=UTC)


def test_threshold_against_maximum_available_dkp():
    points = {name: Decimal(value) for name, value in [("A", 100), ("B", 25), ("C", 24), ("D", 0)]}
    assert list(policy.eligible_parties(points, Decimal(100), 25)) == ["A", "B"]
    assert list(policy.eligible_parties(points, Decimal(100), 0)) == list(points)
    assert not policy.eligible_parties({"A": Decimal(24)}, Decimal(100), 25)
    with pytest.raises(ValueError):
        policy.eligible_parties(points, Decimal(0), 25)


@pytest.mark.parametrize(
    ("reference", "percent", "expected"),
    [("149", 25, "37"), ("150", 25, "38"), ("151", 25, "38"), ("149.5", 0, "0")],
)
def test_minimum_points_round_half_up(reference, percent, expected):
    assert policy.minimum_points(Decimal(reference), percent) == Decimal(expected)


def test_rounded_minimum_is_inclusive_and_keeps_fractional_cp_points():
    points = {"Leader": Decimal(149), "At minimum": Decimal(37), "Below": Decimal("36.99")}
    assert list(policy.eligible_parties(points, Decimal(149), 25)) == ["Leader", "At minimum"]
    assert policy.eligible_parties({"A": Decimal("37.5")}, Decimal(150), 25) == {}


def test_exact_60_40_probabilities():
    points = {
        name: Decimal(value) for name, value in zip("ABCDE", (100, 80, 60, 40, 20), strict=True)
    }
    assert list(policy.weighted_probabilities(points).values()) == [
        Fraction(28, 100),
        Fraction(24, 100),
        Fraction(20, 100),
        Fraction(16, 100),
        Fraction(12, 100),
    ]
    assert sum(policy.weighted_probabilities(points).values()) == 1
    assert policy.weighted_probabilities({"A": Decimal(0), "B": Decimal(0)}) == {
        "A": Fraction(1, 2),
        "B": Fraction(1, 2),
    }
    assert policy.weighted_probabilities({"A": Decimal(100)}) == {"A": Fraction(1)}
    with pytest.raises(ValueError):
        policy.weighted_probabilities({})
    with pytest.raises(ValueError):
        policy.weighted_probabilities({"A": Decimal(-1)})
    assert sum(policy.weighted_probabilities({"A": Decimal(100), "B": Decimal(25)}).values()) == 1


def test_random_ticket_boundaries_are_unbiased():
    points = {"A": Decimal(100), "B": Decimal(25)}
    weights = policy.weighted_probabilities(points)
    assert weights == {"A": Fraction(17, 25), "B": Fraction(8, 25)}
    outcomes = [policy.weighted_winner(points, lambda n, i=i: i) for i in range(25)]
    assert outcomes.count("A") == 17
    assert outcomes.count("B") == 8


def test_round_winners_are_removed_until_every_cp_wins_once():
    points = {"A": Decimal(100), "B": Decimal(80), "C": Decimal(40)}
    rounds = policy.weighted_rounds(points, 5, lambda n: 0)
    assert [round_.winner for round_ in rounds] == ["A", "B", "C", "A", "B"]
    assert set(rounds[1].probabilities) == {"B", "C"}
    assert rounds[2].probabilities == {"C": Fraction(1)}
    assert rounds[0].probabilities == rounds[3].probabilities
    for round_ in rounds:
        assert sum(round_.probabilities.values()) == 1


def test_policy_permissions_validation_and_persistence():
    app = FastAPI()
    app.include_router(routes.router)
    client = TestClient(app)
    storage = {}
    role = "CP_LEADER"

    def reference(path):
        if path == "users/123/role":
            return SimpleNamespace(get=lambda: role)
        assert path == policy.POLICY_PATH
        return SimpleNamespace(
            get=lambda: storage.get(path), set=lambda value: storage.update({path: value})
        )

    claims = {"uid": "123", "discord_id": "123", "firebase": {"sign_in_provider": "custom"}}
    headers = {"Authorization": "Bearer valid"}
    with (
        patch.object(policy.db, "reference", side_effect=reference),
        patch.object(discord_auth.firebase_auth, "verify_id_token", return_value=claims),
    ):
        expected = {"minimum_percent": 25, "dkp_percent": 60, "random_percent": 40}
        assert client.get("/api/loot/policy").json() == expected
        assert client.put("/api/loot/policy", json={"minimum_percent": 30}).status_code == 401
        for denied in [
            "MEMBER",
            "CP_LEADER",
            "ALLY_HEAD",
            "RAID_CALLER",
            "ASSISTANT",
            "ALLY_GENERAL",
            None,
        ]:
            role = denied
            assert (
                client.put(
                    "/api/loot/policy", json={"minimum_percent": 30}, headers=headers
                ).status_code
                == 403
            )
        assert not storage
        for allowed in ["ADMIN", "CO_ADMIN", "CO-ADMIN"]:
            role = allowed
            response = client.put("/api/loot/policy", json={"minimum_percent": 35}, headers=headers)
            assert response.json() == {**expected, "minimum_percent": 35}
        assert client.get("/api/loot/policy").json()["minimum_percent"] == 35
        for invalid in [-1, 101, 25.5, "25", True]:
            assert (
                client.put(
                    "/api/loot/policy", json={"minimum_percent": invalid}, headers=headers
                ).status_code
                == 422
            )
        assert (
            client.put(
                "/api/loot/policy", json={"minimum_percent": 0, "dkp_percent": 90}, headers=headers
            ).status_code
            == 422
        )
