from copy import deepcopy
from datetime import UTC, date, datetime
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from pydantic import ValidationError

from app.schemas.loot import LootDraw
from app.schemas.loot_admin import LootRecord, ManualLootRequest
from app.services import loot, loot_admin


def request():
    return ManualLootRequest.model_validate({
        "draw_date": "2026-12-29",
        "reason": "Missed save",
        "draw": {
            "id": str(uuid4()),
            "mode": "weighted",
            "participants": ["Alpha", "Beta", "Gamma"],
            "lots": [{"winner": "Alpha", "items": [{"name": "Ring", "count": 1}]}],
        },
    })


class ManualLootTests(TestCase):
    def test_requires_full_pool_and_does_not_relax_normal_weighted(self):
        value = request()
        with self.assertRaises(ValidationError):
            LootDraw.model_validate(value.draw.model_dump())
        invalid = value.model_dump(mode="json")
        invalid["draw"]["participants"] = ["Beta"]
        with self.assertRaises(ValidationError):
            ManualLootRequest.model_validate(invalid)
        invalid = value.model_dump(mode="json")
        invalid["draw_date"] = "2099-01-01"
        with self.assertRaises(ValidationError):
            ManualLootRequest.model_validate(invalid)

    def test_save_idempotent_and_duplicate_detected(self):
        data = {}
        def transaction(callback):
            data.update(callback(deepcopy(data)))
        with patch.object(loot_admin.db, "reference", return_value=SimpleNamespace(
            transaction=transaction, get=lambda: deepcopy(data)
        )):
            value = request()
            loot_admin.save_manual(value, "admin")
            loot_admin.save_manual(value, "admin")
            self.assertEqual(len(data), 1)
            with self.assertRaises(loot.DrawConflict):
                loot_admin.save_manual(request(), "admin")
            record = LootRecord.model_validate(next(iter(data.values())))
            self.assertEqual(record.draw_date, date(2026, 12, 29))
            self.assertEqual(record.saved_by, "admin")
            self.assertIsNone(record.draw.weighted)
            self.assertEqual(record.manual.reason, "Missed save")
            rows = loot.aggregate_draws(data)
            self.assertEqual([(r.name, r.played, r.won) for r in rows],
                             [("Alpha", 1, 1), ("Beta", 1, 0), ("Gamma", 1, 0)])
            history = loot_admin.history("official", "weighted", "", date(2026, 12, 29),
                                         date(2026, 12, 29), 0, 25)
            self.assertEqual(history.total, 1)
            self.assertEqual(history.parties[0].won, 1)
            self.assertIsNotNone(history.records[0].manual)
            data[str(value.draw.id)]["voided"] = {"at": datetime.now(UTC).isoformat(),
                                                "by": "admin", "reason": "mistake"}
            self.assertEqual(loot.aggregate_draws(data), [])

    def test_legacy_record_still_valid(self):
        data = request().draw.model_dump(mode="json")
        data["mode"] = "classic"
        parsed = LootRecord.model_validate({
            "draw": data, "saved_at": "2026-12-28T20:00:00Z", "saved_by": "admin"
        })
        self.assertIsNone(parsed.manual)
        self.assertEqual(parsed.draw_date, date(2026, 12, 28))
