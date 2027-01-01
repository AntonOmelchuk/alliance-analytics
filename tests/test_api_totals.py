import unittest

from fastapi import FastAPI, Response
from fastapi.testclient import TestClient

from app.services.api_totals import ApiTotals, CountApiResponses


class ApiTotalsTest(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        self.totals = ApiTotals()
        app.add_middleware(CountApiResponses, totals=self.totals)

        @app.get("/api/example/{code}")
        def example(code: int):
            if code == 500:
                raise RuntimeError("failure before response")
            return Response("test", status_code=code)

        self.client = TestClient(app, raise_server_exceptions=False)

    def test_only_response_totals_survive(self):
        before = self.totals.snapshot()
        for code in (200, 401, 503, 500):
            result = self.client.get(
                f"/api/example/{code}?private=abc", headers={"X-Test": "secret"}
            )
            self.assertEqual(result.status_code, code)
        self.assertEqual(
            self.totals.snapshot(),
            {"since": before["since"], "requests": 4, "serverErrors": 2},
        )
        self.assertEqual(ApiTotals().snapshot()["requests"], 0)

    def test_health_checks_preflights_and_diagnostics_do_not_inflate_totals(self):
        for path in ("/", "/api/ping", "/api/ping/", "/api/system/status", "/api/system/activity"):
            self.client.get(path)
        self.client.options("/api/example/200")
        self.assertEqual(self.totals.snapshot()["requests"], 0)
