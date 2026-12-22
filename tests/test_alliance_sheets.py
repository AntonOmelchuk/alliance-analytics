import unittest
from io import StringIO
from unittest.mock import patch

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routers import analytics, auth, players
from app.services import alliance_roster as roster
from app.services import data_processor as data

HEADER = "Clan,CP Class,Ally Status,CP Leader,CP Name,Link for CP Dkp\n"
PARTIES = HEADER + (
    "Arcane,Archers, Active ,R, Riders ,private\n"
    "Nobody,Nukers,active,W,RIDERS,\n"
    ",,Seasonal,F,Utopia,\n"
    ",,Inactive,G,Old,\n"
    ",Warlords,Active,V,Assassins,\n"
    ",,Active,, ,\n"
)


class AllianceSheetsTest(unittest.TestCase):
    def setUp(self):
        api = FastAPI()
        for router in (analytics.router, players.router, auth.router):
            api.include_router(router)
        self.client = TestClient(api)
        for key, value in (("_expires", 0), ("_parties", [])):
            mock = patch.object(roster, key, value)
            mock.start()
            self.addCleanup(mock.stop)

    def test_sheet_drives_board_and_verified_profiles_with_one_fetch(self):
        response = httpx.Response(200, text=PARTIES, request=httpx.Request("GET", "https://test"))
        with (
            patch.object(roster.httpx, "get", return_value=response) as fetch,
            patch("app.services.players.get_cp_directory", return_value={}),
            patch.object(auth, "get_verified_discord_id", return_value="123"),
        ):
            parties = self.client.get("/api/alliance/parties").json()
            self.assertEqual([p["name"] for p in parties], ["Assassins", "Riders", "Utopia"])
            self.assertEqual(parties[0]["clan"], "")
            self.assertEqual(parties[1]["clan"], "Arcane")
            self.assertEqual(parties[2]["status"], "seasonal")
            self.assertNotIn("private", str(parties))
            self.assertEqual(
                self.client.get("/api/auth/profile/cps").json(), ["Assassins", "Riders", "Utopia"]
            )
            fetch.assert_called_once()

    def test_manual_cp_is_public_without_links_and_does_not_mutate_sheet_cache(self):
        records = {
            "Legacy": {"url": "private"},
            " riders ": {"manualRoster": {"status": "seasonal"}},
            "New": {"url": "private", "manualRoster": {"status": "active", "clan": "Ally"}},
        }
        sheet = roster.parse_parties(PARTIES)
        with (
            patch("app.services.players.get_alliance_parties", return_value=sheet),
            patch("app.services.players.get_cp_directory", return_value=records),
            patch.object(auth, "get_verified_discord_id", return_value="123"),
        ):
            parties = self.client.get("/api/alliance/parties").json()
            names = ["Assassins", "New", "Riders", "Utopia"]
            self.assertEqual([p["name"] for p in parties], names)
            self.assertEqual(self.client.get("/api/auth/profile/cps").json(), names)
            self.assertTrue(parties[1]["manual"])
            self.assertEqual(parties[1]["clan"], "Ally")
            self.assertEqual(parties[2]["status"], "active")
            self.assertNotIn("private", str(parties))
            records.clear()
            self.assertEqual(len(self.client.get("/api/alliance/parties").json()), 3)

    def test_unavailable_sheet_falls_back_to_firebase_for_profiles(self):
        with (
            patch.object(roster.httpx, "get", side_effect=httpx.TimeoutException("timeout")),
            patch.object(auth, "get_verified_discord_id", return_value="123"),
            patch("app.services.players.get_cp_directory", return_value={"Legacy": ""}),
        ):
            self.assertEqual(self.client.get("/api/alliance/parties").status_code, 503)
            self.assertEqual(self.client.get("/api/auth/profile/cps").json(), ["Legacy"])

    def test_invalid_or_empty_sheet_is_not_an_empty_alliance(self):
        for body in ("<html>sign in</html>", HEADER, HEADER + ",,Inactive,,Old,"):
            with self.assertRaises(ValueError):
                roster.parse_parties(body)

    def test_mixed_epic_dates_ignore_placeholders_and_preserve_totals(self):
        sheet = StringIO(
            "Date,Epic,Shared,CP,Date of Epic Share,Value,Stock\n"
            "15-Dec,Orfen,TRUE,Riders,16/12,,\n"
            "16/12,Core,FALSE,,,7,STOCK\n"
            "18/12,Core,FALSE,,,7,Core\n"
            ",Zaken,FALSE,,,50,Zaken\n"
            ",,FALSE,,,,Antharas\n"
            ",Total,FALSE,,,,\n"
            "31/02,Core,FALSE,,,,\n"
            ",Core,TRUE,Riders,,,\n"
            ",Orfen,,,,,\n"
        )
        with (
            patch.object(data.settings, "epic_csv_url", sheet),
            patch.object(data.settings, "firebase_database_url", None),
        ):
            payload = self.client.get("/api/epics").json()["data"]
        self.assertEqual(payload["summary"]["total_farmed"], 4)
        self.assertEqual(payload["summary"]["total_shared"], 1)
        self.assertEqual(payload["summary"]["unassigned_count"], 3)
        self.assertEqual(payload["epics_breakdown"]["Core"]["unassigned"], 2)
        self.assertEqual(payload["all_farmed_epics"][0]["share_date"], "16-Dec")
        self.assertEqual(
            [x["farm_date"] for x in payload["unassigned_loot"]], ["16-Dec", "18-Dec", ""]
        )
