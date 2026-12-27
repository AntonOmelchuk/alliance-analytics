from datetime import UTC, datetime
from unittest import TestCase

from app.services.clan_pvp import clan_pvp_event
from app.services.push_worker import _build_events_schedule


class ClanPvpTests(TestCase):
    def test_recurring_alerts_skip_weekends(self):
        for day, hour, expected in [(23, 18, 23), (25, 19, 28), (26, 18, 28), (27, 18, 28)]:
            event = clan_pvp_event(datetime(2026, 12, day, hour, tzinfo=UTC))
            self.assertTrue(event["is_pvp"])
            self.assertEqual(
                event["timestamp"], datetime(2026, 12, expected, 19, tzinfo=UTC).timestamp() * 1000
            )

    def test_disable_skips_consecutive_dates_only_for_clan_pvp(self):
        now = datetime(2026, 12, 25, 18, tzinfo=UTC)
        disabled = {"2026-12-25": True, "2026-12-28": True, "2026-12-29": False}
        events = {"QA": {"type": "qa", "respawnTimestamp": now.timestamp() + 3600}}
        before = _build_events_schedule(events, now)
        after = _build_events_schedule(events, now, disabled)
        self.assertEqual(
            after.pop("clan-pvp")["timestamp"],
            datetime(2026, 12, 29, 19, tzinfo=UTC).timestamp() * 1000,
        )
        self.assertEqual(before.pop("clan-pvp")["timestamp"], (now.timestamp() + 3600) * 1000)
        self.assertEqual(after, before)
