from unittest import TestCase
from unittest.mock import Mock, patch

from app.api.routers import push
from app.schemas.push import PushAlertRequest


class PushAlertRouteTests(TestCase):
    def test_disable_missing_subscription_returns_empty_without_writing(self):
        data = PushAlertRequest(
            endpoint="https://fcm.googleapis.com/fcm/send/test",
            keys={"p256dh": "public", "auth": "secret"},
            event_id="Baium",
            alert=None,
        )
        ref = Mock()

        def transaction(callback):
            result = callback(None)
            if result is None:
                raise ValueError("Value must not be none.")
            return result

        ref.transaction.side_effect = transaction
        with patch.object(push.db, "reference", return_value=ref):
            self.assertEqual(push.update_push_alert(data), {"alerts": {}})
        ref.transaction.assert_called_once()
        ref.set.assert_not_called()
