import unittest

import pandas as pd

from app.services.data_processor import analyze_clan_data


class DkpPointsTests(unittest.TestCase):
    def test_identical_cp_rows_count_once_before_summary_and_pareto(self):
        rows = pd.DataFrame("", index=range(5), columns=range(12))
        rows.iloc[1:, 1] = ["Leader", "Sibby", " sibby ", "Zero"]
        rows.iloc[1:, 2] = [318, "82", 82, 0]
        rows.iloc[1:, 11] = [0.1, 0, "0", 0]

        result = analyze_clan_data(rows, excluded_cps=set())
        self.assertEqual(result["summary"], {
            "total_points": 400,
            "average_points": 133.33,
            "top_cp": "Leader",
            "total_cps": 3,
        })
        self.assertEqual(result["pareto"], [
            {"cp_name": "Leader", "points": 318, "contribution_pct": 79.5,
             "cumulative_pct": 79.5, "gb_pts_ratio": 0.1},
            {"cp_name": "Sibby", "points": 82, "contribution_pct": 20.5,
             "cumulative_pct": 100.0, "gb_pts_ratio": 0.0},
        ])

    def test_short_sheet_deduplicates_and_preserves_exclusions(self):
        rows = pd.DataFrame([
            ["", "", ""], [1, "Sibby", 82], [2, "Sibby", 82],
            [3, "Excluded", 900],
        ])
        result = analyze_clan_data(rows, excluded_cps={"excluded"})
        self.assertEqual(result["summary"]["total_points"], 82)
        self.assertEqual(result["summary"]["total_cps"], 1)
        self.assertEqual(len(result["pareto"]), 1)

    def test_conflicting_snapshots_are_not_silently_discarded(self):
        rows = pd.DataFrame([
            ["", "", ""], [1, "Alpha", 82], [2, "Alpha", 200],
        ])
        with self.assertLogs("app.services.data_processor", level="WARNING"):
            result = analyze_clan_data(rows, excluded_cps=set())
        self.assertEqual(result["summary"]["total_points"], 282)
        self.assertEqual(len(result["pareto"]), 2)
