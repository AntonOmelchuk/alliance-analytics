import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier
from unittest.mock import Mock, patch

import pandas as pd
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routers import analytics
from app.services import dashboard as board
from app.services import data_processor as data


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(data, "utc_today", return_value=date(2026, 12, 12)))
        self.clock = self.enterContext(patch.object(board, "monotonic", return_value=1000))
        self.wall = self.enterContext(patch.object(board, "time", return_value=100000))
        self.enterContext(patch.object(board, "points", board.DashboardCache(board.load_points)))
        self.enterContext(patch.object(board, "epics", board.DashboardCache(board.load_epics)))
        api = FastAPI()
        api.include_router(analytics.router)
        self.client = TestClient(api)

    def advance(self, seconds):
        self.clock.return_value += seconds
        self.wall.return_value += seconds

    def test_combined_snapshot_loads_four_inputs_concurrently_and_filters_both_sheets(self):
        together = Barrier(4, timeout=3)

        def sheet(_url, **kwargs):
            together.wait()
            if "header" not in kwargs:
                return pd.DataFrame(
                    [["", "", ""], [1, "BrB1", 850], [2, "Old", 555], [3, "Skip", 99]]
                )
            history = pd.DataFrame("", index=range(5), columns=range(49))
            history.iloc[3, 5:7] = ["Old", "Skip"]
            history.iloc[4, 5:7] = [10, 9]
            history.iloc[2:5, 48] = [850, "BrB1", 9]
            history.iloc[4, :3] = [28, "Core", "12-Dec"]
            return history

        def exclusions(path, *, strict):
            together.wait()
            self.assertTrue(strict)
            return {"old"} if path == "inactive_cp.json" else {"skip"}

        with (
            patch.object(data, "read_dashboard_csv", side_effect=sheet) as csv,
            patch.object(data, "_fetch_firebase_name_set", side_effect=exclusions) as firebase,
        ):
            first = self.client.get("/api/alliance-stats").json()
            self.assertEqual(first["status"], "success")
            self.assertFalse(first["stale"])
            self.assertEqual(first["updated_at"], 100000)
            payload = first["data"]
            self.assertEqual([cp["cp_name"] for cp in payload["stats"]["pareto"]], ["BrB1"])
            event = payload["timeline"]["timeline"][0]
            self.assertEqual(payload["timeline"]["event_dates"], ["2026-12-12"])
            self.assertEqual(set(event) - data.TIMELINE_FIELDS, {"BrB1"})
            self.assertEqual(payload["summary"]["weekly_mvp_cp"], "BrB1")
            self.assertEqual(payload["summary"]["total_events"], 1)
            self.advance(299)
            self.assertEqual(self.client.get("/api/alliance-stats").json(), first)
            self.assertEqual((csv.call_count, firebase.call_count), (2, 2))
            self.advance(1)
            self.assertEqual(self.client.get("/api/alliance-stats").json()["updated_at"], 100300)
            self.assertEqual((csv.call_count, firebase.call_count), (4, 4))

    def test_warmup_primes_once_then_only_refreshes_recently_viewed_dashboards(self):
        load = Mock(side_effect=["startup", "on-demand", "background"])
        cache = board.DashboardCache(load)
        cache.warm()
        self.advance(3600)
        cache.warm()
        load.assert_called_once()
        self.assertEqual(cache.get()["data"], "on-demand")
        self.advance(30)
        cache.warm()
        self.assertEqual(load.call_count, 2)
        self.advance(240)
        cache.warm()
        self.assertEqual(cache.get()["data"], "background")
        self.advance(901)
        cache.warm()
        self.assertEqual(load.call_count, 3)

    def test_warmup_failure_does_not_poll_unused_data(self):
        load = Mock(side_effect=TimeoutError())
        cache = board.DashboardCache(load)
        with self.assertLogs(board.logger, level="WARNING"):
            cache.warm()
        self.advance(3600)
        cache.warm()
        load.assert_called_once()

    def test_concurrent_readers_and_manual_refresh_share_work(self):
        load = Mock(side_effect=["v1", "v2"])
        cache = board.DashboardCache(load)
        with ThreadPoolExecutor(max_workers=8) as pool:
            values = list(pool.map(cache.get, [False] * 12))
            self.assertTrue(all(value["data"] == "v1" for value in values))
            self.advance(29)
            self.assertEqual(cache.get(refresh=True)["data"], "v1")
            self.advance(1)
            values = list(pool.map(cache.get, [True] * 12))
            self.assertTrue(all(value["data"] == "v2" for value in values))
        self.assertEqual(load.call_count, 2)

    def test_stale_on_failure_backoff_recovery_and_max_age(self):
        load = Mock(side_effect=["v1", TimeoutError(), "v2", TimeoutError()])
        cache = board.DashboardCache(load)
        old = cache.get()
        self.advance(31)
        with self.assertLogs(board.logger, level="WARNING"):
            self.assertEqual(cache.get(refresh=True), {**old, "stale": True})
        self.advance(29)
        self.assertTrue(cache.get(refresh=True)["stale"])
        self.assertEqual(load.call_count, 2)
        self.advance(1)
        self.assertEqual(cache.get(), {"data": "v2", "updated_at": 100061, "stale": False})
        self.advance(86400)
        with (
            self.assertLogs(board.logger, level="WARNING"),
            self.assertRaises(board.SnapshotUnavailable),
        ):
            cache.get()

    def test_empty_epic_history_cannot_replace_a_working_result(self):
        good = {
            **data.EMPTY_EPIC_PAYLOAD,
            "all_farmed_epics": [
                {"id": "1", "epic_name": "QA", "farm_date": "12-Dec", "is_shared": False}
            ],
        }
        with patch.object(data, "get_epic_data", side_effect=[good, data.EMPTY_EPIC_PAYLOAD]):
            first = self.client.get("/api/epics").json()
            self.advance(300)
            with self.assertLogs(board.logger, level="WARNING"):
                fallback = self.client.get("/api/epics").json()
            self.assertEqual(fallback, {**first, "stale": True})

    def test_cold_failure_is_retryable_and_does_not_publish_empty_data(self):
        with patch.object(data, "get_epic_data", return_value=data.EMPTY_EPIC_PAYLOAD) as load:
            with self.assertLogs(board.logger, level="WARNING"):
                response = self.client.get("/api/epics")
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.headers["Retry-After"], "30")
            self.assertEqual(self.client.get("/api/epics?refresh=true").status_code, 503)
            load.assert_called_once()
