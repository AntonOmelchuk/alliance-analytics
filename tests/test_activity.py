import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routers import activity as routes
from app.core import discord_auth
from app.core.web_origins import DEV_ORIGIN
from app.services import activity
from app.services.api_totals import ApiTotals


class FakeRef:
    def __init__(self, data, path):
        self.data = data
        self.path = path

    def get(self):
        if self.path in self.data:
            return self.data[self.path]
        return {k.split("/")[-1]: v for k, v in self.data.items() if k.startswith(self.path + "/")}

    def set(self, value):
        self.data[self.path] = value

    def delete(self):
        self.data.pop(self.path, None)

    def child(self, key):
        return FakeRef(self.data, self.path + "/" + key)

    def transaction(self, callback):
        value = callback(self.get())
        if value is None:
            self.delete()
        else:
            self.set(value)


class ActivityTest(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.state.api_totals = ApiTotals()
        app.include_router(routes.router)
        self.client = TestClient(app)
        self.headers = {"Origin": DEV_ORIGIN}
        self.member = {**self.headers, "Authorization": "Bearer valid"}
        self.payload = {
            "installation": str(uuid4()),
            "version": "1.8.0",
            "build": "123456abcde1",
            "mode": "browser",
            "platform": "iOS",
            "browser": "Safari",
        }
        self.db = {
            "users/123": {"char_name": "Natira", "username": "alias", "originalIP": "private"},
            "users/123/role": "ADMIN",
        }
        self.enterContext(
            patch.object(activity.db, "reference", side_effect=lambda p: FakeRef(self.db, p))
        )
        self.claims = self.enterContext(patch.object(discord_auth.firebase_auth, "verify_id_token"))
        self.claims.return_value = {
            "uid": "123",
            "discord_id": "123",
            "role": "ADMIN",
            "firebase": {"sign_in_provider": "custom"},
        }
        routes._requests.clear()

    def send(self, headers=None, **changes):
        return self.client.post(
            "/api/system/activity",
            json={**self.payload, **changes},
            headers=headers or self.headers,
        )

    def get(self, query="environment=dev", headers=None):
        return self.client.get("/api/system/status?" + query, headers=headers or self.member)

    def test_live_role_required_even_with_an_old_admin_token(self):
        self.assertEqual(self.get(headers=self.headers).status_code, 401)
        for role in ("CO_ADMIN", "MEMBER", None):
            self.db["users/123/role"] = role
            self.assertEqual(self.get().status_code, 403)
        self.claims.return_value["firebase"]["sign_in_provider"] = "anonymous"
        self.assertEqual(self.get().status_code, 403)
        self.assertEqual(self.send(self.member).status_code, 403)

    def test_member_identity_is_verified_and_updates_replace_the_same_browser(self):
        self.assertEqual(self.send(self.member).status_code, 204)
        self.assertEqual(self.send(self.member, mode="pwa").status_code, 204)
        result = self.get()
        self.assertIn("no-store", result.headers["Cache-Control"])
        (member,) = result.json()["members"]
        self.assertEqual(member["nickname"], "Natira")
        self.assertEqual(member["mode"], "pwa")
        self.assertNotIn(self.payload["installation"], result.text)
        self.assertNotIn("private", result.text)
        self.assertEqual(self.get("environment=production").json()["members"], [])

    def test_guests_are_grouped_and_cannot_erase_member_records(self):
        self.send(self.member)
        self.send()
        self.send(installation=str(uuid4()))
        (group,) = self.get().json()["guests"]
        self.assertEqual(group["count"], 2)
        self.assertEqual(set(group), {"count", "version", "build", "mobile", "mode"})
        for headers, expected in [(self.headers, 1), (self.member, 0)]:
            result = self.client.post(
                "/api/system/activity/remove",
                json={"installation": self.payload["installation"]},
                headers=headers,
            )
            self.assertEqual(result.status_code, 204)
            self.assertEqual(len(self.get().json()["members"]), expected)

    def test_reject_unknown_sources_and_untrusted_fields(self):
        self.assertEqual(self.send({"Origin": DEV_ORIGIN + ".example.org"}).status_code, 403)
        for key, value in [
            ("nickname", "admin"),
            ("lastSeen", 123),
            ("build", "x" * 41),
            ("mode", "anything"),
            ("installation", "../users"),
        ]:
            self.assertEqual(self.send(**{key: value}).status_code, 422)
        self.assertFalse(self.get().json()["guests"])

    def test_time_window_and_cleanup(self):
        self.send()
        self.send(self.member)
        now = int(time.time())
        with patch("app.services.activity.time.time", return_value=now + 2 * activity.DAY):
            self.assertFalse(self.get("environment=dev&period=day").json()["members"])
            self.assertTrue(self.get().json()["members"])
        with patch("app.services.activity.time.time", return_value=now + 8 * activity.DAY):
            result = self.get().json()
            self.assertEqual(result["members"], [])
            self.assertEqual(result["guests"], [])
            self.assertEqual(set(result["api"]), {"since", "requests", "serverErrors"})
            activity.prune_inactive()
        self.assertEqual(set(self.db), {"users/123", "users/123/role"})

    def test_write_limit(self):
        self.enterContext(patch("app.api.routers.activity.get_client_ip", return_value="local"))
        with patch.object(routes, "time") as clock:
            clock.monotonic.return_value = 123456
            for _ in range(30):
                self.assertEqual(self.send().status_code, 204)
            self.assertEqual(self.send().status_code, 429)
