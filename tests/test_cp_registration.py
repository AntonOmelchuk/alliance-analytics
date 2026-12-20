import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routers import auth, players
from app.core import discord_auth
from app.services import players as player_service


class CpRegistrationTest(unittest.TestCase):
    def setUp(self):
        app = FastAPI()
        app.include_router(auth.router)
        app.include_router(players.router)
        self.client = TestClient(app)

    def test_verified_profile_sees_directory_names_without_sheet_urls(self):
        path = "/api/auth/profile/cps"
        claims = {"uid": "123", "discord_id": "123", "firebase": {"sign_in_provider": "custom"}}
        records = {
            "Riders": {"url": "https://docs.google.com/spreadsheets/d/riders/edit#gid=12"},
            "Dark Crystal": "https://docs.google.com/spreadsheets/d/roster/edit",
            "Pending sheet": {"url": ""},
        }
        self.assertEqual(self.client.get(path).status_code, 401)
        with (
            patch.object(discord_auth.firebase_auth, "verify_id_token", return_value=claims),
            patch.object(player_service, "get_alliance_parties", return_value=[]),
            patch.object(player_service.db, "reference", return_value=Mock(get=lambda: records)),
        ):
            response = self.client.get(path, headers={"Authorization": "Bearer fixture"})
            self.assertEqual(response.json(), ["Dark Crystal", "Pending sheet", "Riders"])
            claims["firebase"]["sign_in_provider"] = "anonymous"
            self.assertEqual(
                self.client.get(path, headers={"Authorization": "Bearer fixture"}).status_code,
                403,
            )

    def test_roster_uses_configured_tab_and_deduplicates_nicknames(self):
        url = "https://docs.google.com/spreadsheets/d/riders/export?format=csv&gid=12"
        response = httpx.Response(
            200,
            text='Title\nDate\n,,,,,Aurora,"Citrine, II",Aurora,,null\n',
            request=httpx.Request("GET", url),
        )
        record = Mock(
            get=lambda: {
                "Riders": {"url": "https://docs.google.com/spreadsheets/d/riders/edit#gid=12"}
            }
        )
        with (
            patch.object(player_service.db, "reference", return_value=record),
            patch.object(player_service.httpx, "get", return_value=response) as request,
        ):
            self.assertEqual(
                self.client.get("/api/cp-players", params={"cp": "Riders"}).json(),
                ["Aurora", "Citrine, II"],
            )
            request.assert_called_once_with(url, follow_redirects=True, timeout=10)

    def test_missing_roster_returns_empty_list(self):
        records = {"Name only": {"url": ""}, "Legacy": "", "No URL field": {"active": True}}
        with (
            patch.object(player_service.db, "reference", return_value=Mock(get=lambda: records)),
            patch.object(player_service.httpx, "get") as request,
        ):
            for cp in (*records, "Manually entered"):
                with self.subTest(cp=cp):
                    response = self.client.get("/api/cp-players", params={"cp": cp})
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.json(), [])
            request.assert_not_called()

    def test_new_discord_user_receives_member_profile_and_repeat_login_preserves_it(self):
        discord = AsyncMock()
        discord.post.return_value = SimpleNamespace(
            status_code=200, json=lambda: {"access_token": "fixture"}
        )
        discord.get.return_value = SimpleNamespace(
            status_code=200, json=lambda: {"id": "123", "username": "fixture"}
        )
        discord_client = AsyncMock()
        discord_client.__aenter__.return_value = discord
        profile = None

        def transaction(update):
            nonlocal profile
            profile = update(profile)
            return profile

        with (
            patch.object(auth.httpx, "AsyncClient", return_value=discord_client),
            patch.object(auth.db, "reference", return_value=Mock(transaction=transaction)) as ref,
            patch.object(auth.firebase_auth, "create_custom_token", return_value=b"custom") as mint,
        ):
            first = self.client.post("/api/auth/discord", json={"code": "fixture"}).json()
            self.assertEqual(first["user"]["role"], "MEMBER")
            self.assertFalse(first["user"]["is_setup_complete"])
            self.assertEqual(first["token"], "custom")
            ref.assert_called_with("users/123")
            mint.assert_called_with("123", developer_claims={"discord_id": "123", "role": "MEMBER"})
            profile.update(cp_name="Riders", char_name="Aurora", is_setup_complete=True)
            second = self.client.post("/api/auth/discord", json={"code": "second"}).json()
            self.assertEqual(second["user"]["char_name"], "Aurora")
            self.assertTrue(second["user"]["is_setup_complete"])
