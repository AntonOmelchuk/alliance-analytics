from copy import deepcopy
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from firebase_admin import exceptions

from app.api.routers import loot as public_routes
from app.api.routers import loot_admin as routes
from app.api.routers import loot_weighted as weighted_routes
from app.core import discord_auth
from app.schemas.loot_policy import LootPolicy
from app.services import loot, loot_weighted


class FakeDB:
    def __init__(self):
        self.data = {}
        self.role = "ADMIN"
        self.fail_pending_cleanup = False
        self.before_pending_cleanup = None

    def reference(self, path):
        def get():
            if path == "users/123/role":
                return self.role
            if path in (loot.DRAW_PATH, loot.TEST_DRAW_PATH):
                return {
                    key.removeprefix(path + "/"): deepcopy(value)
                    for key, value in self.data.items()
                    if key.startswith(path + "/")
                }
            return deepcopy(self.data.get(path))

        def set_value(value):
            if value is None:
                self.data.pop(path, None)
            else:
                self.data[path] = deepcopy(value)

        def transaction(callback):
            if path.startswith(loot_weighted.TEST_PENDING_PATH + "/"):
                if self.before_pending_cleanup:
                    hook = self.before_pending_cleanup
                    self.before_pending_cleanup = None
                    hook()
                if self.fail_pending_cleanup:
                    raise exceptions.UnavailableError("Mock cleanup failure")
            value = callback(get())
            if value is None:
                # Firebase Admin Reference.set_if_unchanged rejects None.
                raise ValueError("Value must not be none.")
            set_value(value)
            return deepcopy(value)

        return SimpleNamespace(get=get, set=set_value, transaction=transaction)


def classic():
    return {
        "id": str(uuid4()),
        "mode": "classic",
        "participants": ["Alpha", "Beta"],
        "lots": [
            {"winner": "Alpha", "description": "Ring"},
            {"winner": "Beta", "description": "Sword"},
        ],
    }


@pytest.fixture
def setup():
    app = FastAPI()
    app.include_router(public_routes.router)
    app.include_router(weighted_routes.router)
    app.include_router(routes.router)
    client = TestClient(app)
    database = FakeDB()
    roster = [SimpleNamespace(name=name, status="active") for name in ("Alpha", "Beta")]
    weekly = (
        date(2026, 12, 15),
        date(2026, 12, 22),
        {"alpha": "Alpha", "beta": "Beta"},
        {"alpha": Decimal(149), "beta": Decimal(37)},
        Decimal(149),
        8,
    )
    headers = {"Authorization": "Bearer valid"}
    claims = {"uid": "123", "discord_id": "123", "firebase": {"sign_in_provider": "custom"}}
    with (
        patch.object(loot.db, "reference", side_effect=database.reference),
        patch.object(routes, "get_roster", return_value=roster),
        patch.object(public_routes, "get_roster", return_value=roster),
        patch.object(discord_auth.firebase_auth, "verify_id_token", return_value=claims),
        patch.object(loot_weighted.weekly_loot_points, "weekly_points", return_value=weekly),
        patch.object(
            loot_weighted.loot_policy, "read_policy", return_value=LootPolicy(minimum_percent=25)
        ),
    ):
        yield client, database, headers


def test_admin_permissions_on_every_route(setup):
    client, db, headers = setup
    id = str(uuid4())
    preview = client.get("/api/loot/weighted/preview").json()
    request = {
        "snapshot_id": preview["snapshot_id"],
        "participants": ["Alpha"],
        "lots": [{"description": "Ring"}],
    }
    cases = [
        ("GET", "/api/loot/admin/history", None),
        ("GET", f"/api/loot/admin/history/{id}", None),
        ("POST", f"/api/loot/admin/history/{id}/void", {"reason": "incorrect draw"}),
        ("DELETE", f"/api/loot/admin/test/history/{id}", None),
        ("POST", "/api/loot/admin/test/draws", classic()),
        ("POST", "/api/loot/admin/test/weighted/roll", request),
        ("POST", "/api/loot/admin/test/weighted/save", {"id": id}),
    ]
    for method, url, body in cases:
        assert client.request(method, url, json=body).status_code == 401
        for role in ("CP_LEADER", "ASSISTANT", "ALLY_HEAD", "MEMBER", None):
            db.role = role
            assert client.request(method, url, json=body, headers=headers).status_code == 403
    assert not db.data
    for role in ("ADMIN", "CO_ADMIN", "CO-ADMIN"):
        db.role = role
        response = client.get("/api/loot/admin/history", headers=headers)
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"


def test_classic_test_records_delete_and_never_count_in_official_stats(setup):
    client, db, headers = setup
    draw = classic()
    id = draw["id"]
    path = "/api/loot/admin/test/draws"
    for _ in range(2):
        assert client.post(path, json=draw, headers=headers).status_code == 200
    assert client.get("/api/loot/stats").json() == {"parties": []}
    history = client.get("/api/loot/admin/history?scope=test", headers=headers).json()
    assert history["total"] == history["counted"] == 1
    assert history["records"][0]["id"] == id
    assert history["lots"] == 2
    assert history["parties"][0] == {"name": "Alpha", "played": 1, "won": 1}
    assert (
        client.get(f"/api/loot/admin/history/{id}?scope=test", headers=headers).json()["draw"]["id"]
        == id
    )
    assert client.get(f"/api/loot/admin/history/{id}", headers=headers).status_code == 404
    assert (
        client.post(
            f"/api/loot/admin/history/{id}/void", json={"reason": "not official"}, headers=headers
        ).status_code
        == 404
    )
    for _ in range(2):
        assert (
            client.delete(f"/api/loot/admin/test/history/{id}", headers=headers).status_code == 200
        )
    assert "draw" not in db.data[f"{loot.TEST_DRAW_PATH}/{id}"]
    assert client.post(path, json=draw, headers=headers).status_code == 409
    assert client.get("/api/loot/admin/history?scope=test", headers=headers).json()["total"] == 0
    assert client.get("/api/loot/stats").json() == {"parties": []}


def test_weighted_mixed_scopes_and_idempotent_test_save_delete(setup):
    client, db, headers = setup
    preview = client.get("/api/loot/weighted/preview").json()
    request = {
        "snapshot_id": preview["snapshot_id"],
        "participants": ["Alpha", "Beta"],
        "lots": [{"description": "Ring"}],
    }
    official = client.post("/api/loot/weighted/roll", json=request, headers=headers).json()
    test = client.post("/api/loot/admin/test/weighted/roll", json=request, headers=headers).json()
    assert db.data[f"{loot_weighted.PENDING_PATH}/123"]["id"] == official["id"]
    assert db.data[f"{loot_weighted.TEST_PENDING_PATH}/123"]["id"] == test["id"]
    assert (
        client.post("/api/loot/weighted/save", json={"id": test["id"]}, headers=headers).status_code
        == 409
    )
    assert (
        client.post(
            "/api/loot/admin/test/weighted/save", json={"id": official["id"]}, headers=headers
        ).status_code
        == 409
    )
    for _ in range(2):
        assert (
            client.post(
                "/api/loot/admin/test/weighted/save", json={"id": test["id"]}, headers=headers
            ).status_code
            == 200
        )
    assert db.data[f"{loot_weighted.TEST_PENDING_PATH}/123"] == {"saved_id": test["id"]}
    assert client.get("/api/loot/stats").json() == {"parties": []}
    assert (
        client.post(
            "/api/loot/weighted/save", json={"id": official["id"]}, headers=headers
        ).status_code
        == 200
    )
    assert len(client.get("/api/loot/stats").json()["parties"]) == 2
    assert (
        client.delete(f"/api/loot/admin/test/history/{official['id']}", headers=headers).status_code
        == 404
    )
    assert (
        client.delete(f"/api/loot/admin/test/history/{test['id']}", headers=headers).status_code
        == 200
    )
    assert (
        client.post(
            "/api/loot/admin/test/weighted/save", json={"id": test["id"]}, headers=headers
        ).status_code
        == 409
    )
    assert client.get("/api/loot/admin/history", headers=headers).json()["total"] == 1
    assert client.get("/api/loot/admin/history?scope=test", headers=headers).json()["total"] == 0


def prepare_test_draw(client, headers):
    preview = client.get("/api/loot/weighted/preview").json()
    response = client.post(
        "/api/loot/admin/test/weighted/roll",
        json={
            "snapshot_id": preview["snapshot_id"],
            "participants": ["Alpha", "Beta"],
            "lots": [{"description": "Ring"}],
        },
        headers=headers,
    )
    assert response.status_code == 200
    return response.json()


def test_committed_save_succeeds_even_if_pending_cleanup_fails(setup):
    client, db, headers = setup
    draw = prepare_test_draw(client, headers)
    path = f"{loot.TEST_DRAW_PATH}/{draw['id']}"
    pending_path = f"{loot_weighted.TEST_PENDING_PATH}/123"
    save = "/api/loot/admin/test/weighted/save"
    db.fail_pending_cleanup = True
    response = client.post(save, json={"id": draw["id"]}, headers=headers)
    assert response.status_code == 200
    assert response.json()["id"] == draw["id"]
    original = deepcopy(db.data[path])
    assert db.data[pending_path]["id"] == draw["id"]

    db.fail_pending_cleanup = False
    assert client.post(save, json={"id": draw["id"]}, headers=headers).status_code == 200
    assert db.data[path] == original
    assert db.data[pending_path] == {"saved_id": draw["id"]}
    assert client.get("/api/loot/admin/history?scope=test", headers=headers).json()["total"] == 1
    assert client.get("/api/loot/stats").json() == {"parties": []}


@pytest.mark.parametrize("replace_pending", [True, False])
def test_pending_cleanup_handles_newer_or_missing_draft(setup, replace_pending):
    client, db, headers = setup
    draw = prepare_test_draw(client, headers)
    pending_path = f"{loot_weighted.TEST_PENDING_PATH}/123"
    newer = {**deepcopy(db.data[pending_path]), "id": str(uuid4())}

    def change_pending():
        if replace_pending:
            db.data[pending_path] = newer
        else:
            db.data.pop(pending_path)

    db.before_pending_cleanup = change_pending
    save = "/api/loot/admin/test/weighted/save"
    assert client.post(save, json={"id": draw["id"]}, headers=headers).status_code == 200
    expected = newer if replace_pending else {"saved_id": draw["id"]}
    assert db.data[pending_path] == expected
    assert client.post(save, json={"id": draw["id"]}, headers=headers).status_code == 200
    assert db.data[pending_path] == expected
    assert client.get("/api/loot/admin/history?scope=test", headers=headers).json()["total"] == 1


def test_official_void_keeps_record_audit_and_recalculates_stats_filters_pagination(setup):
    client, db, headers = setup
    first, second = classic(), classic()
    for draw, saved in [
        (first, "2026-12-15T10:30:00+00:00"),
        (second, "2026-12-22T19:30:00+00:00"),
    ]:
        assert client.post("/api/loot/draws", json=draw, headers=headers).status_code == 200
        db.data[f"{loot.DRAW_PATH}/{draw['id']}"]["saved_at"] = saved
    id = first["id"]
    path = f"/api/loot/admin/history/{id}/void"
    assert client.post(path, json={"reason": "  "}, headers=headers).status_code == 422
    assert (
        client.post(path, json={"reason": "Incorrect official draw"}, headers=headers).status_code
        == 200
    )
    assert client.post(path, json={"reason": "Other reason"}, headers=headers).status_code == 200
    assert client.post("/api/loot/draws", json=first, headers=headers).status_code == 200
    detail = client.get(f"/api/loot/admin/history/{id}", headers=headers).json()
    assert detail["draw"]["id"] == id
    assert detail["voided"]["reason"] == "Incorrect official draw"
    assert detail["voided"]["by"] == "123"
    stats = client.get("/api/loot/stats").json()["parties"]
    assert stats == [
        {"name": "Alpha", "played": 1, "won": 1},
        {"name": "Beta", "played": 1, "won": 1},
    ]
    history = client.get("/api/loot/admin/history?limit=1&offset=1", headers=headers).json()
    assert history["total"] == 2 and history["counted"] == history["voided"] == 1
    assert history["records"][0]["id"] == id and history["records"][0]["voided"]
    filtered = client.get(
        "/api/loot/admin/history?cp=alpha&start=2026-12-22&end=2026-12-22&mode=classic",
        headers=headers,
    ).json()
    assert filtered["total"] == 1
    assert filtered["parties"] == [{"name": "Alpha", "played": 1, "won": 1}]
    assert client.get("/api/loot/admin/history?mode=weighted", headers=headers).json()["total"] == 0
    assert (
        client.get(
            "/api/loot/admin/history?start=2026-12-22&end=2026-12-15", headers=headers
        ).status_code
        == 422
    )
    assert client.get("/api/loot/admin/history?scope=invalid", headers=headers).status_code == 422
