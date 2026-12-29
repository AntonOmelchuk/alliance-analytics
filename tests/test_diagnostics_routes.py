import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routers import diagnostics as routes
from app.core.web_origins import DEV_ORIGIN


class DiagnosticsRoutesTest(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(routes.router)
        self.client = TestClient(app)
        routes._requests.clear()
        self.identity = self.enterContext(patch.object(routes, "get_verified_discord_id"))
        self.reference = self.enterContext(patch.object(routes.db, "reference"))
        self.log = self.enterContext(patch.object(routes, "diagnostics"))
        self.url = "/api/system/diagnostics"

    def test_admin_only(self):
        self.identity.return_value = None
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.identity.return_value = "123"
        for role in ("CO_ADMIN", "MEMBER", None):
            self.reference.return_value.get.return_value = role
            self.assertEqual(self.client.get(self.url).status_code, 403)
        self.log.history.assert_not_called()
        self.reference.return_value.get.return_value = "ADMIN"
        self.log.history.return_value = []
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["Cache-Control"])

    def test_allowlisted_origin_and_payload_and_quota(self):
        payload = {"code": "runtime_error"}
        headers = {"Origin": DEV_ORIGIN}
        self.assertEqual(self.client.post(self.url, json=payload).status_code, 403)
        self.assertEqual(
            self.client.post(
                self.url, json={**payload, "message": "private"}, headers=headers
            ).status_code,
            422,
        )
        for _ in range(6):
            self.assertEqual(
                self.client.post(self.url, json=payload, headers=headers).status_code, 204
            )
        self.assertEqual(self.client.post(self.url, json=payload, headers=headers).status_code, 429)
        self.log.record.assert_called_with("dev", "frontend", "ERROR", "runtime_error")
        self.assertEqual(self.log.record.call_count, 6)
