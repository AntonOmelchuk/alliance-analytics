import logging
import unittest

from app.services.diagnostics import DAY, ROOT, DiagnosticHandler, Diagnostics


class FakeRef:
    def __init__(self, data, path):
        self.data = data
        self.path = path

    def transaction(self, operation):
        self.data[self.path] = operation(self.data.get(self.path))

    def get(self):
        if self.path == ROOT:
            return {key.split("/")[-1]: value for key, value in self.data.items()}
        return self.data.get(self.path)

    def order_by_key(self):
        return self

    def end_at(self, _):
        return self

    def child(self, key):
        return FakeRef(self.data, f"{self.path}/{key}")

    def delete(self):
        self.data.pop(self.path, None)


class DiagnosticsTest(unittest.TestCase):
    def setUp(self):
        self.log = Diagnostics()
        self.data = {}
        self.now = 21000 * DAY + 150

    def ref(self, path):
        return FakeRef(self.data, path)

    def test_inactive_flush_does_not_touch_database(self):
        def forbidden(_):
            raise AssertionError("No Firebase call expected")

        self.log.flush(forbidden, now=self.now)

    def test_grouping_and_shared_worker_merge(self):
        for _ in range(3):
            self.log.record("dev", "frontend", "ERROR", "runtime_error", now=self.now)
        self.log.flush(self.ref, now=self.now)
        second_worker = Diagnostics()
        second_worker.record("dev", "frontend", "ERROR", "runtime_error", now=self.now + 1)
        second_worker.flush(self.ref, now=self.now + 1)
        rows = self.log.history(self.ref, now=self.now)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["count"], 4)
        self.assertEqual(rows[0]["lastSeen"], self.now + 1)

    def test_failed_flush_retries_without_dropping_events(self):
        self.log.record("dev", "frontend", "ERROR", "runtime_error", now=self.now)

        def unavailable(_):
            raise OSError("offline")

        self.log.flush(unavailable, now=self.now)
        self.log.flush(self.ref, now=self.now)
        self.assertEqual(self.log.history(self.ref, now=self.now)[0]["count"], 1)

    def test_retention_and_prune(self):
        self.log.record("shared", "api", "ERROR", "epics_502", now=self.now - 7 * DAY)
        self.log.flush(self.ref, now=self.now - 7 * DAY)
        self.log.record("production", "frontend", "ERROR", "render_error", now=self.now)
        self.log.flush(self.ref, now=self.now)
        self.assertEqual(len(self.log.history(self.ref, now=self.now)), 1)
        self.log.prune(self.ref, now=self.now)
        self.assertEqual(len(self.data), 1)

    def test_no_raw_message_payload(self):
        from unittest.mock import patch

        handler = DiagnosticHandler()
        record = logging.LogRecord(
            "app.services.players",
            logging.WARNING,
            "",
            0,
            "secret URL and %s",
            ("private member",),
            None,
        )
        with patch("app.services.diagnostics.diagnostics", self.log):
            handler.emit(record)
        self.log.flush(self.ref)
        output = str(self.data)
        self.assertIn("google_sheets", output)
        self.assertNotIn("secret", output)
        self.assertNotIn("private member", output)

    def test_api_errors_do_not_record_raw_paths(self):
        self.log.api_error("/api/cp-activity", 502)
        self.log.api_error("/api/private-name", 500)
        self.log.api_error("/api/private-name", 200)
        self.log.flush(self.ref)
        codes = {row["code"] for row in self.log.history(self.ref)}
        self.assertEqual(codes, {"cp_activity_502", "other_api_500"})
