import unittest
from datetime import date
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routers.players import router
from app.services import party_activity as activity

TODAY = date(2027, 1, 4)
HEADER = [
    "Ally Action",
    "Date",
    "Window",
    "Points",
    "Bonus",
    "Ace",
    "",
    "B",
    "ace",
    "Driver 3",
    "C",
]


def event(day, a="", b=""):
    return ["QA", day, "", "", "", a, "", b]


class PartyActivityTest(unittest.TestCase):
    def test_windows_stable_sort_streaks_and_gaps(self):
        rows = [
            [],
            [],
            HEADER,
            event("28/12/26", "1"),
            event("29/12/26", "1", "true"),
            event("1-Jan", "1.0"),
            event("1-Jan", "", "1"),
            event("4-Jan", "+", "1"),
            event("5-Jan-2027", "1"),
            event("invalid", "1"),
            ["", "1-Jan"],
        ]
        result = activity.parse_activity(rows, TODAY)
        self.assertEqual(result.members, ["Ace", "B"])
        self.assertEqual(set(result.periods), {0, 7, 30, 90})
        a, b = result.periods[7]
        self.assertEqual(
            (a.attended_events, a.total_events, a.max_streak, a.attendance_pct), (3, 4, 2, 75)
        )
        self.assertEqual(b.max_streak, 2)
        self.assertEqual(result.periods[0][0].max_streak, 3)
        self.assertEqual(result.periods[30][0].total_events, 5)

    def test_blank_action_header_keeps_aggregate_statistics_and_legacy_recognition(self):
        header = ["  ", " DATE ", "window", "Points / Activity", "Dominator +1", *HEADER[5:]]
        events = [event("1-Jan", "1"), event("2-Jan", "", "1"), event("3-Jan", "1", "1")]
        self.assertEqual(
            activity.parse_activity([header, *events], TODAY),
            activity.parse_activity([HEADER, *events], TODAY),
        )
        self.assertEqual(activity.parse_activity([header, *events], TODAY).members, ["Ace", "B"])
        # Preserve the other action titles and older Points labels.
        for title in ("Action", "Event"):
            self.assertEqual(
                activity.parse_activity([[title, *HEADER[1:]], *events], TODAY).members,
                ["Ace", "B"],
            )

    def test_blank_action_header_requires_other_template_labels(self):
        header = ["", "Date", "Window", "Points / Activity", "Dominator +1", "Ace"]
        for index, value in ((1, "Character Name"), (2, "Other"), (3, "Totals"), (0, "Notes")):
            with self.subTest(index=index):
                invalid = header.copy()
                invalid[index] = value
                self.assertIsNone(activity.activity_header([invalid]))
                self.assertEqual(
                    activity.parse_activity([invalid, event("1-Jan", "1")], TODAY).members, []
                )

    def test_blank_action_header_used_by_activity_endpoint(self):
        app = FastAPI()
        app.include_router(router)
        client = TestClient(app)
        base = "https://docs.google.com/spreadsheets/d/fixture"
        named = f"{base}/gviz/tq?tqx=out:csv&sheet=AllyActivity&headers=1"
        header = ["", "Date", "Window", "Points / Activity", "Dominator +1", *HEADER[5:]]
        rows = [header, event("1-Jan", "1"), event("2-Jan", "", "1"), event("3-Jan", "1", "1")]
        for url, expected in (
            (f"{base}/edit", named),
            (f"{base}/edit#gid=1154524690", f"{base}/export?format=csv&gid=1154524690"),
        ):
            with (
                self.subTest(url=url),
                patch("app.services.players.get_cp_directory", return_value={"Red": url}),
                patch.object(activity, "_cache", {}),
                patch.object(activity, "utc_today", return_value=TODAY),
                patch.object(activity, "read_cp_rows", return_value=rows) as read,
            ):
                response = client.get("/api/cp-activity", params={"cp": "Red"})
                self.assertEqual(response.status_code, 200)
                data = response.json()
                self.assertEqual(data["members"], ["Ace", "B"])
                self.assertEqual(set(data["periods"]), {"0", "7", "30", "90"})
                self.assertEqual(data["periods"]["7"][0]["attended_events"], 2)
                self.assertEqual(data["periods"]["7"][0]["total_events"], 3)
                read.assert_called_once_with(expected, "Red")

    def test_iron_gates_exclusions_do_not_apply_to_other_parties(self):
        rows = [[*HEADER[:5], "Winson", "A", "Sum of Inactive", "Notes"], event("1-Jan")]
        self.assertEqual(activity.parse_activity(rows, TODAY).members, ["Winson", "A"])
        self.assertEqual(activity.parse_activity(rows, TODAY, iron_gates=True).members, ["A"])

    def test_missing_history_is_not_a_zero_rate(self):
        self.assertFalse(activity.parse_activity([HEADER], TODAY).periods)
        self.assertFalse(activity.parse_activity([["Control panel"]], TODAY).members)
        self.assertNotIn(7, activity.parse_activity([HEADER, event("1-Dec")], TODAY).periods)

    def test_only_configured_sheets_are_read_and_cached(self):
        app = FastAPI()
        app.include_router(router)
        client = TestClient(app)
        url = "https://docs.google.com/spreadsheets/d/fixture/edit#gid=152"
        with (
            patch("app.services.players.get_cp_directory", return_value={"Red": {"url": url}}),
            patch.object(activity, "_cache", {}),
            patch.object(activity, "utc_today", return_value=TODAY),
            patch.object(
                activity, "read_cp_rows", return_value=[HEADER, event("1-Jan", "1")]
            ) as read,
        ):
            for name in ["Red", "red"]:
                data = client.get("/api/cp-activity", params={"cp": name}).json()
                self.assertEqual(data["periods"]["7"][0]["attended_events"], 1)
                self.assertNotIn("docs.google", str(data))
            empty = client.get("/api/cp-activity", params={"cp": "Blue"}).json()
            self.assertEqual(empty, {"members": [], "periods": {}})
            read.assert_called_once_with(
                "https://docs.google.com/spreadsheets/d/fixture/export?format=csv&gid=152", "Red"
            )

    def test_plain_workbook_link_selects_ally_activity_with_header(self):
        url = "https://docs.google.com/spreadsheets/d/sample/edit?usp=sharing"
        expected = "https://docs.google.com/spreadsheets/d/sample/gviz/tq?tqx=out:csv&sheet=AllyActivity&headers=1"
        with (
            patch("app.services.players.get_cp_directory", return_value={"Red": url}),
            patch.object(activity, "_cache", {}),
            patch.object(
                activity, "read_cp_rows", return_value=[HEADER, event("1-Jan", "1")]
            ) as read,
        ):
            result = activity.get_party_activity("Red")
            read.assert_called_once_with(expected, "Red")
            self.assertEqual(result.members, ["Ace", "B"])

    def test_nickname_picker_never_exposes_control_panel_numbers_as_names(self):
        from app.services import players

        url = "https://docs.google.com/spreadsheets/d/sample/edit?gid=1"
        control = [["", "Character Name"], ["1", "Ace"], ["2", "B", "", "", "", "489", "11%"]]
        with (
            patch.object(players, "get_cp_directory", return_value={"Red": url}),
            patch.object(
                players, "read_cp_rows", side_effect=[control, [HEADER, event("2-Jan", "1")]]
            ),
        ):
            self.assertEqual(players.get_cp_players("Red"), ["Ace", "B"])
