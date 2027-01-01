from unittest import TestCase

from app.services.push_alert_state import (
    AlertLimit,
    DeviceMismatch,
    NoAlertMutation,
    change_alert,
    consume_if_unchanged,
    read_alerts,
    valid_event_key,
)


class PushAlertStateTests(TestCase):
    def update(self, current, event_id, alert=None, revision="new", keys=None):
        return change_alert(
            current,
            endpoint="https://fcm.googleapis.com/fcm/send/example",
            keys=keys or {"p256dh": "public", "auth": "secret"},
            event_id=event_id,
            alert=alert,
            lang="en",
            discord_id=None,
            revision=revision,
        )

    def test_single_update_preserves_other_alerts(self):
        current = self.update(None, "Baium", {"leadTimeMinutes": 15})
        result = self.update(current, "Zaken", {"leadTimeMinutes": 30})
        self.assertEqual(set(read_alerts(result)), {"Baium", "Zaken"})
        self.assertEqual(set(read_alerts(self.update(result, "Baium"))), {"Zaken"})

    def test_wrong_device_credentials_rejected(self):
        current = self.update(None, "Baium", {"leadTimeMinutes": 15})
        with self.assertRaises(DeviceMismatch):
            self.update(current, "Baium", keys={"p256dh": "public", "auth": "wrong"})

    def test_limit_and_rearm(self):
        current = None
        for i in range(5):
            current = self.update(current, f"event{i}", {"leadTimeMinutes": 30})
        with self.assertRaises(AlertLimit):
            self.update(current, "sixth", {"leadTimeMinutes": 30})
        result = self.update(current, "event0", {"leadTimeMinutes": 5})
        self.assertEqual(read_alerts(result)["event0"]["leadTimeMinutes"], 5)

    def test_worker_does_not_consume_new_revision(self):
        old = {"leadTimeMinutes": 30, "revision": "old"}
        new = {"leadTimeMinutes": 30, "revision": "new"}
        current = {"endpoint": "test", "keys": {"auth": "test"}, "alerts": {"Baium": old, "Zaken": new}}
        result = consume_if_unchanged(current, "Baium", old)
        self.assertEqual(result, {**current, "alerts": {"Zaken": new}})
        self.assertEqual(current["alerts"]["Baium"], old)
        self.assertEqual(consume_if_unchanged({"alerts": {"Baium": old}}, "Baium", old), {"alerts": {}})
        for missing_or_changed in (None, {"alerts": {}}, {"alerts": {"Baium": new}}):
            with self.assertRaises(NoAlertMutation):
                consume_if_unchanged(missing_or_changed, "Baium", old)

    def test_no_subscription_on_disable_and_valid_keys(self):
        with self.assertRaises(NoAlertMutation):
            self.update(None, "Baium")
        self.assertTrue(valid_event_key("Capture The Base-04:00"))
        for key in ("", "a/b", "a.b", "$bad", "a\n"):
            self.assertFalse(valid_event_key(key))
