from datetime import UTC, datetime, timedelta
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock, patch

from app.services import push_worker


class PushAlertWorkerTests(IsolatedAsyncioTestCase):
    async def run_worker(self, *, delivered, recurring=False, minutes_until=30, sent=None):
        alert = {"leadTimeMinutes": 30, "revision": "revision-a"}
        endpoint = "https://fcm.googleapis.com/fcm/send/test"
        now = datetime.now(UTC)
        event_at = int((now + timedelta(minutes=minutes_until)).timestamp() * 1000)
        event = {"title": "Baium", "timestamp": event_at, "type": "baium", "is_pvp": recurring}
        tracker = sent if sent is not None else set()
        reference = Mock()
        reference.side_effect = lambda path: Mock(get=Mock(return_value=(
            {"events": {}} if path == "regroups" else {
                "device": {"endpoint": endpoint, "alerts": {"Baium": alert}}
            }
        )))

        with (
            patch.object(push_worker.db, "reference", reference),
            patch.object(push_worker, "_build_events_schedule", return_value={"Baium": event}),
            patch.object(push_worker, "SENT_TRACKER", tracker),
            patch.object(push_worker, "send_notification", return_value=delivered) as send,
            patch.object(push_worker, "_consume_alert") as consume,
        ):
            await push_worker.check_and_send_push_notifications()
            return send, consume, tracker

    async def test_successful_one_shot_is_consumed(self):
        send, consume, tracker = await self.run_worker(delivered=True)
        send.assert_called_once()
        consume.assert_called_once()
        self.assertEqual(len(tracker), 1)

    async def test_failed_delivery_is_not_consumed_or_deduplicated(self):
        send, consume, tracker = await self.run_worker(delivered=False)
        send.assert_called_once()
        consume.assert_not_called()
        self.assertEqual(tracker, set())

    async def test_recurring_alert_stays_armed(self):
        send, consume, tracker = await self.run_worker(delivered=True, recurring=True)
        send.assert_called_once()
        consume.assert_not_called()
        self.assertEqual(len(tracker), 1)

    async def test_expired_one_shot_is_cleaned_without_sending(self):
        send, consume, tracker = await self.run_worker(delivered=False, minutes_until=-1)
        send.assert_not_called()
        consume.assert_called_once()
        self.assertEqual(tracker, set())

    def test_cleanup_uses_parent_transaction_with_non_null_value(self):
        old = {"leadTimeMinutes": 30, "revision": "old"}
        new = {"leadTimeMinutes": 30, "revision": "new"}
        current = {"endpoint": "test", "keys": {"auth": "secret"}, "alerts": {"Baium": old, "Zaken": new}}
        ref = Mock()

        def transaction(callback):
            result = callback(current)
            if result is None:
                raise ValueError("Value must not be none.")
            self.assertEqual(result, {**current, "alerts": {"Zaken": new}})
            return result

        ref.transaction.side_effect = transaction
        with (
            patch.object(push_worker.db, "reference", return_value=ref) as reference,
            patch.object(push_worker.logger, "exception") as error,
        ):
            push_worker._consume_alert("device", "Baium", old)
        error.assert_not_called()
        reference.assert_called_once_with("push_subscriptions/device")
        ref.transaction.assert_called_once()

    def test_cleanup_aborts_when_subscription_or_revision_changes(self):
        old = {"leadTimeMinutes": 30, "revision": "old"}
        new = {"leadTimeMinutes": 30, "revision": "new"}
        for current in (None, {"alerts": {"Baium": new}}):
            ref = Mock()
            ref.transaction.side_effect = lambda callback: callback(current)
            with (
                patch.object(push_worker.db, "reference", return_value=ref),
                patch.object(push_worker.logger, "exception") as error,
            ):
                push_worker._consume_alert("device", "Baium", old)
                error.assert_not_called()
