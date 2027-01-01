from types import SimpleNamespace
from unittest import TestCase

from app.services.epic_badges import epic_badge_count


class EpicBadgeTests(TestCase):
    def test_returns_only_farmed_total_and_freshness(self):
        data = SimpleNamespace(
            summary=SimpleNamespace(total_farmed=124, total_shared=110),
            all_farmed_epics=[{"id": "unstable-sheet-id"}],
        )
        snapshot = {"data": data, "updated_at": 123, "stale": False}
        self.assertEqual(
            epic_badge_count(snapshot),
            {"total_farmed": 124, "updated_at": 123, "stale": False},
        )

    def test_stale_status_is_preserved(self):
        snapshot = {
            "data": SimpleNamespace(summary=SimpleNamespace(total_farmed=123)),
            "updated_at": 42,
            "stale": True,
        }
        self.assertTrue(epic_badge_count(snapshot)["stale"])
