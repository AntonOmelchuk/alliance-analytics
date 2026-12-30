import asyncio
from unittest.mock import patch

from app.core import respawn_mcp


def test_allowlist():
    async def names():
        return await respawn_mcp.mcp.list_tools()
    tools = asyncio.run(names())
    assert {tool.name for tool in tools} == {"get_update_policy_status", "get_loot_draw_count"}
    assert all(tool.annotations.readOnlyHint for tool in tools)


def test_read_only_operations():
    with patch.object(respawn_mcp, "_read", return_value={"a": True, "b": True}) as read:
        assert respawn_mcp.get_loot_draw_count()["stored_records"] == 2
        read.assert_called_once_with("loot_history/v1/draws")
    with patch.object(respawn_mcp, "_read", return_value=None):
        assert not respawn_mcp.get_update_policy_status()["exists"]


def test_project_guard():
    respawn_mcp.check_project("reborn-5f1dc", "https://reborn-5f1dc.firebaseio.com")
    for project, url in [
        ("other", "https://reborn-5f1dc.firebaseio.com"),
        ("reborn-5f1dc", "https://other.firebaseio.com"),
        ("reborn-5f1dc", "http://reborn-5f1dc.firebaseio.com"),
    ]:
        try:
            respawn_mcp.check_project(project, url)
        except ValueError:
            pass
        else:
            raise AssertionError("Unexpected project accepted")
