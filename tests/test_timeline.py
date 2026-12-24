import csv
import unittest
from datetime import date
from io import StringIO
from unittest.mock import patch

import pandas as pd
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routers import analytics
from app.services import data_processor as data


def activities():
    # AV is the former final column, AW the first omitted one. There are gaps
    # before, between and after parties, including a new column beyond BH.
    sheet = StringIO()
    writer = csv.writer(sheet)
    for cells in (
        {},
        {},
        {5: "1,234.5", 47: 23, 48: 850, 49: 391, 50: 67, 55: 8, 59: 10, 80: 0},
        {
            5: "Early",
            47: "Boundary",
            48: " BrB1 ",
            49: "BrB2",
            50: " OLD ",
            51: "  ",
            55: "Ignore",
            57: "date",
            59: "Last",
            80: "New",
        },
        {0: 23, 1: "QA", 2: "01-Dec", 5: 3, 47: 8, 48: 10, 49: "2.5", 57: 12, 59: 0},
        {0: 9, 1: "Core", 2: "02-Dec", 48: 9, 49: "-", 59: "#N/A"},
        {0: 9, 1: "Baium", 2: "03-Dec", 50: 9, 51: 9, 55: 9, 57: 9},
        {0: 4, 1: "Orfen", 48: 4},
        {0: 0, 1: "Zaken", 2: "04-Dec", 48: 0},
        {0: 4, 2: "05-Dec", 59: 1, 80: 3},
    ):
        writer.writerow([cells.get(i, "") for i in range(82)])
    sheet.seek(0)
    return pd.read_csv(sheet, header=None)


class TimelineTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(data, "utc_today", return_value=date(2026, 12, 5)))
        app = FastAPI()
        app.include_router(analytics.router)
        self.client = TestClient(app)
        self.sheet = self.enterContext(patch.object(data.pd, "read_csv", return_value=activities()))
        self.ignore = self.enterContext(
            patch.object(data, "get_cp_ignore_list", return_value={"ignore"})
        )
        self.inactive = self.enterContext(
            patch.object(data, "get_inactive_cp_list", return_value={"old"})
        )

    def test_all_named_columns_keep_their_positions_in_snapshot_and_timeline(self):
        payload = self.client.get("/api/timeline").json()["data"]
        points = {cp["cp_name"]: cp["points"] for cp in payload["current_snapshot"]}
        self.assertEqual(
            points, {"Early": 1234, "Boundary": 23, "BrB1": 850, "BrB2": 391, "Last": 10}
        )
        rows = payload["timeline"]
        self.assertEqual([row["date"] for row in rows], ["01-Dec", "02-Dec", "05-Dec"])
        self.assertEqual(
            {k: v for k, v in rows[0].items() if k not in data.TIMELINE_FIELDS},
            {"Early": 3, "Boundary": 8, "BrB1": 10, "BrB2": 2, "Last": 0, "New": 0},
        )
        self.assertEqual([row["BrB1"] for row in rows], [10, 9, 0])
        self.assertEqual(rows[1]["BrB2"], 0)
        self.assertEqual(rows[2]["New"], 3)
        self.assertEqual(rows[2]["Last"], 1)
        self.assertEqual(rows[2]["event_label"], "05-Dec - Event")

    def test_summary_uses_same_filtered_rows_without_extra_reads(self):
        summary = self.client.get("/api/timeline").json()["summary"]
        self.sheet.assert_called_once()
        self.ignore.assert_called_once()
        self.inactive.assert_called_once()
        self.assertEqual(summary["weekly_mvp_cp"], "BrB1")
        self.assertEqual(summary["total_events"], 3)
        self.assertEqual(summary["peak_event_label"], "01-Dec - QA")
        self.assertEqual(summary, self.client.get("/api/summary").json()["data"])

    def test_incomplete_sheets_return_empty_rankings(self):
        for frame in (
            pd.DataFrame(),
            pd.DataFrame(index=range(3), columns=range(60)),
            pd.DataFrame(index=range(7), columns=range(5)),
        ):
            self.sheet.return_value = frame
            payload = self.client.get("/api/timeline").json()
            self.assertEqual(
                payload["data"], {"current_snapshot": [], "timeline": [], "event_dates": []}
            )
            self.assertEqual(payload["summary"]["total_events"], 0)


class AttendancePeriodTests(unittest.TestCase):
    def test_sheet_dates_across_new_year_and_leap_day(self):
        labels = ["29-Feb", "01.12.26", "29/12/26", "bad", "31/12", "01-Jan", "2027-01-02"]
        records = [{"date": label} for label in labels]
        self.assertEqual(
            data.event_dates(records, date(2027, 1, 2)),
            [
                "2024-02-29",
                "2026-12-01",
                "2026-12-29",
                None,
                "2026-12-31",
                "2027-01-01",
                "2027-01-02",
            ],
        )

    def test_week_counts_all_events_on_seven_dates_and_excludes_future(self):
        rows = [
            {"date": "28-Dec", "Old": 50, "total_players": 50},
            {"date": "29-Dec", "Early": 14, "total_players": 14},
            *[{"date": "04-Jan", "Late": 1, "total_players": 3} for _ in range(10)],
            {"date": "05-Jan-2027", "Future": 20, "total_players": 20},
        ]
        today = date(2027, 1, 4)
        with patch.object(data, "utc_today", return_value=today):
            summary = data.get_summary_cards_data(
                {"timeline": rows, "event_dates": data.event_dates(rows, today)}
            )
        self.assertEqual(summary["weekly_mvp_cp"], "Early")
        self.assertEqual(summary["weekly_avg_turnout"], 4)
        self.assertEqual(summary["peak_event_players"], 50)
        self.assertEqual(summary["total_events"], 13)

    def test_turnout_rounds_half_up_like_the_browser(self):
        with patch.object(data, "utc_today", return_value=date(2026, 12, 24)):
            summary = data.get_summary_cards_data(
                {
                    "timeline": [{"total_players": n} for n in (2, 2, 2, 3)],
                    "event_dates": ["2026-12-24"] * 4,
                }
            )
        self.assertEqual(summary["weekly_avg_turnout"], 2.3)

    def test_empty_week_does_not_fall_back_to_old_events(self):
        with patch.object(data, "utc_today", return_value=date(2026, 12, 24)):
            summary = data.get_summary_cards_data(
                {"timeline": [{"Old": 9, "total_players": 9}], "event_dates": ["2026-12-17"]}
            )
        self.assertEqual(summary["weekly_mvp_cp"], "N/A")
        self.assertEqual(summary["weekly_avg_turnout"], 0)
