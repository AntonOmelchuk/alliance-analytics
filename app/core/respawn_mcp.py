"""Private, read-only MCP server for the Respawn Firebase project."""
import os
from urllib.parse import urlsplit

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

PROJECT = "reborn-5f1dc"
mcp = FastMCP("Respawn Firebase", host="127.0.0.1", port=8877,
              stateless_http=True, json_response=True)
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False,
                            idempotentHint=True, openWorldHint=False)


def check_project(project: str, url: str) -> None:
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    valid = (
        host == f"{PROJECT}.firebaseio.com"
        or host == f"{PROJECT}-default-rtdb.firebaseio.com"
        or (host.startswith(f"{PROJECT}-default-rtdb.")
            and host.endswith(".firebasedatabase.app"))
        or host == f"{PROJECT}-default-rtdb.firebasedatabase.app"
    )
    if project != PROJECT or not valid or parsed.scheme != "https" or (
        parsed.username or parsed.password or parsed.port or parsed.query or parsed.fragment
        or parsed.path not in ("", "/")
    ):
        raise ValueError("Unexpected Firebase project")


def _read(path: str):
    import firebase_admin
    from firebase_admin import credentials, db

    try:
        try:
            app = firebase_admin.get_app()
        except ValueError:
            cred = credentials.Certificate(os.environ["FIREBASE_CREDENTIALS_PATH"])
            url = os.environ["FIREBASE_DATABASE_URL"]
            check_project(cred.project_id, url)
            app = firebase_admin.initialize_app(cred, {"databaseURL": url})
        return db.reference(path, app=app).get(shallow=True)
    except Exception:
        raise RuntimeError("Firebase read failed") from None


@mcp.tool(annotations=READ_ONLY)
def get_update_policy_status() -> dict:
    """Read whether the app update policy exists, without returning private values."""
    value = _read("app_update_policy")
    return {"project": PROJECT, "exists": value is not None,
            "fields": len(value) if isinstance(value, dict) else 0}


@mcp.tool(annotations=READ_ONLY)
def get_loot_draw_count() -> dict:
    """Count official stored draw records, including voided records."""
    value = _read("loot_history/v1/draws")
    if value is not None and not isinstance(value, dict):
        raise RuntimeError("Unexpected loot history format")
    return {"project": PROJECT, "stored_records": len(value or {})}


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
