from datetime import UTC, datetime
from unittest import TestCase

from app.services.clan_pvp import clan_pvp_event


class ClanPvpTests(TestCase):
    def test_recurring_alerts_skip_sunday(self):
        for day, hour, expected in [(23, 18, 23), (23, 19, 24), (26, 18, 26), (26, 20, 28), (27, 18, 28)]:
            event = clan_pvp_event(datetime(2026, 12, day, hour, tzinfo=UTC))
            self.assertTrue(event["is_pvp"])
            self.assertEqual(event["timestamp"], datetime(2026, 12, expected, 19, tzinfo=UTC).timestamp() * 1000)
