import copy
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routers import loot as routes
from app.core import discord_auth
from app.schemas.loot import LootDraw
from app.services import loot


def payload():
    return {
        "id": str(uuid4()),
        "mode": "classic",
        "participants": ["Alpha", "Beta", "Gamma"],
        "lots": [
            {"winner": "Alpha", "items": [{"name": "Ring", "count": 1}], "description": ""},
            {"winner": "Beta", "items": [], "description": "Necklace"},
        ],
    }


class FakeDB:
    def __init__(self):
        self.role = "CP_LEADER"
        self.draws = {}

    def reference(self, path):
        if path == "users/123/role":
            return SimpleNamespace(get=lambda: self.role)
        if path == loot.DRAW_PATH:
            return SimpleNamespace(get=lambda: self.draws or None)
        key = path.split("/")[-1]

        def transaction(callback):
            # Firebase drops empty arrays from objects. Simulate their absence on readback.
            result = callback(copy.deepcopy(self.draws.get(key)))
            for lot in result["draw"]["lots"]:
                if not lot.get("items"):
                    lot.pop("items", None)
            self.draws[key] = copy.deepcopy(result)
            return result

        return SimpleNamespace(transaction=transaction)


def test_save_roles_idempotence_and_public_aggregate():
    app = FastAPI()
    app.include_router(routes.router)
    client = TestClient(app)
    database = FakeDB()
    roster = [SimpleNamespace(name=name, status="active") for name in payload()["participants"]]
    headers = {"Authorization": "Bearer valid"}
    claims = {"uid": "123", "discord_id": "123", "firebase": {"sign_in_provider": "custom"}}
    with (
        patch.object(loot.db, "reference", side_effect=database.reference),
        patch.object(routes, "get_roster", return_value=roster),
        patch.object(discord_auth.firebase_auth, "verify_id_token", return_value=claims),
    ):
        assert client.post("/api/loot/draws", json=payload()).status_code == 401
        for role in ["MEMBER", None, "OTHER"]:
            database.role = role
            assert (
                client.post("/api/loot/draws", json=payload(), headers=headers).status_code == 403
            )
        assert not database.draws
        for role in routes.SAVE_ROLES:
            database.role = role
            draw = payload()
            assert client.post("/api/loot/draws", json=draw, headers=headers).status_code == 200
            assert client.post("/api/loot/draws", json=draw, headers=headers).status_code == 200
            draw["lots"][0]["items"][0]["count"] = 2
            assert client.post("/api/loot/draws", json=draw, headers=headers).status_code == 409
        count = len(routes.SAVE_ROLES)
        result = client.get("/api/loot/stats")
        assert result.json() == {
            "parties": [
                {"name": "Alpha", "played": count, "won": count},
                {"name": "Beta", "played": count, "won": count},
                {"name": "Gamma", "played": count, "won": 0},
            ]
        }
        assert "saved_by" not in result.text
        invalid = payload()
        invalid["participants"].append("Unofficial")
        assert client.post("/api/loot/draws", json=invalid, headers=headers).status_code == 422
        assert len(database.draws) == count


def test_rounds_and_counts():
    draw = payload()
    draw["lots"].extend(
        [
            {"winner": "Gamma", "description": "Sword"},
            {"winner": "Alpha", "description": "Shield"},
        ]
    )
    model = LootDraw.model_validate(draw)
    stats = loot.aggregate_draws({str(model.id): {"draw": model.model_dump(mode="json")}})
    assert [(row.name, row.played, row.won) for row in stats] == [
        ("Alpha", 1, 1),
        ("Beta", 1, 1),
        ("Gamma", 1, 1),
    ]


def test_invalid_draws():
    app = FastAPI()
    app.include_router(routes.router)
    client = TestClient(app)
    for field, value in [
        ("participants", ["Alpha", "alpha"]),
        ("lots", [{"winner": "Unknown", "description": "Ring"}]),
        ("lots", [{"winner": "Alpha", "description": " "}]),
        ("lots", [{"winner": "Alpha", "description": "Ring"}] * 2),
    ]:
        draw = payload()
        draw[field] = value
        assert client.post("/api/loot/draws", json=draw).status_code == 422
