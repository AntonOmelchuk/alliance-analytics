from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routers import loot as history_routes
from app.api.routers import loot_weighted as routes
from app.core import discord_auth
from app.schemas.loot_policy import LootPolicy
from app.services import loot
from app.services import loot_weighted as weighted
from app.services.weekly_loot_points import WeeklyPointsUnavailable, summarize_week


def frame():
    return pd.DataFrame(
        [
            ["", "", "", "", "", "", "", ""],
            ["", "", "", "", "", "", "", ""],
            ["", "", "", "", "", "10000", "12000", "0"],
            [
                "Total Players",
                "Ally Action",
                "Date",
                "Window Open (Server Time)",
                "Unofficial Lost",
                "Alpha",
                "Beta",
                "Gamma",
            ],
            ["999", "QA", "21/12/26", "", "", "999", "999", "999"],
            ["99", "Core", "22/12/26", "19:40", "", "10", "1", "0"],
            ["99", "Siege", "27/12/26", "", "", "2", "11", "0"],
            ["99", "Baium", "28/12/26", "06:00", "", "2.5", "2", "1"],
            ["999", "QA", "29/12/26", "00:01", "", "999", "999", "999"],
        ]
    )


def test_weekly_raw_points_use_highest_weekly_total_not_sum_of_event_maxima():
    points, reference, events = summarize_week(
        frame(),
        {"alpha", "beta", "gamma", "missing"},
        "2026-12-22",
        "2026-12-29",
        date(2026, 12, 29),
    )
    assert points == {"alpha": Decimal("14.5"), "beta": Decimal(14), "gamma": Decimal(1)}
    assert reference == Decimal("14.5")  # not 23.5, not total DKP balance
    assert events == 3
    assert "missing" not in points
    invalid = frame()
    invalid.iat[5, 5] = "#N/A"
    with pytest.raises(WeeklyPointsUnavailable):
        summarize_week(invalid, {"alpha"}, "2026-12-22", "2026-12-29", date(2026, 12, 29))


class FakeDB:
    def __init__(self):
        self.data = {}
        self.role = "CP_LEADER"

    def reference(self, path):
        if path == "users/123/role":
            return SimpleNamespace(get=lambda: self.role)
        if path == loot.DRAW_PATH:
            return SimpleNamespace(
                get=lambda: {
                    key.split("/")[-1]: value
                    for key, value in self.data.items()
                    if key.startswith(loot.DRAW_PATH + "/")
                }
            )
        return SimpleNamespace(
            get=lambda: self.data.get(path),
            set=lambda value: self.data.update({path: value}),
            transaction=lambda callback: self.data.update({path: callback(self.data.get(path))}),
        )


def test_weighted_routes_preview_roll_save_idempotence_and_permissions():
    app = FastAPI()
    app.include_router(routes.router)
    app.include_router(history_routes.router)
    client = TestClient(app)
    database = FakeDB()
    headers = {"Authorization": "Bearer valid"}
    claims = {"uid": "123", "discord_id": "123", "firebase": {"sign_in_provider": "custom"}}
    weekly = (
        date(2026, 12, 22),
        date(2026, 12, 29),
        {"alpha": "Alpha", "beta": "Beta", "gamma": "Gamma", "missing": "Missing"},
        {"alpha": Decimal(149), "beta": Decimal(37), "gamma": Decimal("36.99")},
        Decimal(149),
        8,
    )
    with (
        patch.object(weighted.db, "reference", side_effect=database.reference),
        patch.object(discord_auth.firebase_auth, "verify_id_token", return_value=claims),
        patch.object(weighted.weekly_loot_points, "weekly_points", return_value=weekly),
        patch.object(
            weighted.loot_policy, "read_policy", return_value=LootPolicy(minimum_percent=25)
        ) as rules,
    ):
        preview = client.get("/api/loot/weighted/preview").json()
        assert preview["minimum_points"] == "37"
        assert [row["name"] for row in preview["parties"] if row["eligible"]] == ["Alpha", "Beta"]
        assert preview["parties"][-1]["points"] is None
        request = {
            "snapshot_id": preview["snapshot_id"],
            "participants": ["Beta"],
            "lots": [{"description": "Ring"}, {"description": "Shield"}],
        }
        # Selection must not change the leader-based minimum.
        assert (
            client.post(
                "/api/loot/weighted/roll", json={**request, "participants": ["Gamma"]}
            ).status_code
            == 422
        )
        guest = client.post("/api/loot/weighted/roll", json=request).json()
        assert guest["lots"][0]["winner"] == "Beta"
        assert not database.data
        order = client.post(
            "/api/loot/weighted/queue", json={k: v for k, v in request.items() if k != "lots"}
        )
        assert order.json() == ["Beta"]
        assert not database.data
        assert (
            client.post(
                "/api/loot/weighted/save", json={"id": guest["id"]}, headers=headers
            ).status_code
            == 409
        )
        official = client.post("/api/loot/weighted/roll", json=request, headers=headers).json()
        assert official["weighted"]["parties"][0]["points"] == "37"
        assert official["weighted"]["minimum_points"] == "37"
        assert official["weighted"]["rounds"][0][0]["chance"] == 1
        assert client.get("/api/loot/stats").json() == {"parties": []}
        assert client.post("/api/loot/draws", json=official, headers=headers).status_code == 422
        for _ in range(2):
            response = client.post(
                "/api/loot/weighted/save", json={"id": official["id"]}, headers=headers
            )
            assert response.status_code == 200
        assert client.get("/api/loot/stats").json() == {
            "parties": [{"name": "Beta", "played": 1, "won": 1}]
        }
        assert (
            client.post(
                "/api/loot/weighted/save", json={"id": str(uuid4())}, headers=headers
            ).status_code
            == 409
        )
        database.role = "MEMBER"
        assert (
            client.post("/api/loot/weighted/roll", json=request, headers=headers).status_code == 403
        )
        assert (
            client.post(
                "/api/loot/weighted/save", json={"id": official["id"]}, headers=headers
            ).status_code
            == 403
        )
        rules.return_value = LootPolicy(minimum_percent=30)
        assert client.post("/api/loot/weighted/roll", json=request).status_code == 409
