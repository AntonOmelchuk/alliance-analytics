import unittest

from fastapi.testclient import TestClient

from app.core.web_origins import DEV_ORIGIN, discord_callback
from app.main import app


class DevSiteTest(unittest.TestCase):
    def test_callback_does_not_reflect_untrusted_origins(self):
        configured = "https://iron-gates.vercel.app/auth/callback"
        self.assertEqual(discord_callback(DEV_ORIGIN, configured), DEV_ORIGIN + "/auth/callback")
        for origin in [None, "https://iron-gates.vercel.app", DEV_ORIGIN + ".example.org", "null"]:
            self.assertEqual(discord_callback(origin, configured), configured)

    def test_preflight_allows_only_exact_dev_alias_among_previews(self):
        client = TestClient(app)
        for origin in [DEV_ORIGIN, DEV_ORIGIN + ".example.org", "https://other.vercel.app"]:
            response = client.options(
                "/api/auth/discord",
                headers={
                    "Origin": origin,
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "authorization,content-type",
                },
            )
            if origin == DEV_ORIGIN:
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers["access-control-allow-origin"], origin)
            else:
                self.assertNotIn("access-control-allow-origin", response.headers)
