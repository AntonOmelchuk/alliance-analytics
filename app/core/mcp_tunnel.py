"""Optional outbound-only tunnel; failures leave the main API running."""
import asyncio
import hashlib
import io
import logging
import os
import platform
import sys
import tempfile
import zipfile
from pathlib import Path
from urllib.request import urlopen

logger = logging.getLogger(__name__)
VERSION = "v0.0.23"
HASHES = {
    "amd64": "0283587a666e73943e6c1ecfc650e8b63eafa57aa1bd5a87aa6623d531bc8cbd",
    "arm64": "ce2dd7b6b1a33ec09fdd6ea44879ed86ed1ff7170dc24f3b3ac7f31134e84fff",
}


def _install(target: Path):
    arch = {"x86_64": "amd64", "aarch64": "arm64"}[platform.machine()]
    url = (f"https://github.com/openai/tunnel-client/releases/download/{VERSION}/"
           f"tunnel-client-runtime-{VERSION}-linux-{arch}.zip")
    with urlopen(url, timeout=45) as response:
        archive = response.read(40_000_001)
    if hashlib.sha256(archive).hexdigest() != HASHES[arch]:
        raise ValueError("Tunnel runtime integrity check failed")
    with zipfile.ZipFile(io.BytesIO(archive)) as source:
        target.write_bytes(source.read("tunnel-client-runtime"))
    target.chmod(0o700)


async def _stop(child):
    if child and child.returncode is None:
        child.terminate()
        try:
            await asyncio.wait_for(child.wait(), 5)
        except TimeoutError:
            child.kill()
            await child.wait()


async def supervise():
    key = os.environ["RESPAWN_MCP_TUNNEL_API_KEY"]
    tunnel_id = os.environ["RESPAWN_MCP_TUNNEL_ID"]
    common = {k: os.environ[k] for k in ("PATH", "HOME", "SSL_CERT_FILE", "SSL_CERT_DIR")
              if k in os.environ}
    server_env = {**common, **{k: os.environ[k] for k in
                  ("FIREBASE_CREDENTIALS_PATH", "FIREBASE_DATABASE_URL") if k in os.environ}}
    runtime_env = {**common, "CONTROL_PLANE_API_KEY": key}
    while True:
        server = client = None
        try:
            with tempfile.TemporaryDirectory(prefix="respawn-mcp-") as folder:
                binary = Path(folder) / "tunnel-client-runtime"
                await asyncio.to_thread(_install, binary)
                server = await asyncio.create_subprocess_exec(
                    sys.executable, "-m", "app.core.respawn_mcp", env=server_env,
                    stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
                try:
                    client = await asyncio.create_subprocess_exec(
                        str(binary), "run", "--control-plane.api-key", "env:CONTROL_PLANE_API_KEY",
                        "--control-plane.tunnel-id", tunnel_id, "--mcp.server-url",
                        "http://127.0.0.1:8877/mcp", "--mcp.startup-wait-timeout", "20s",
                        "--health.listen-addr", "127.0.0.1:0",
                        "--log.level", "warn", env=runtime_env,
                        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
                    logger.info("Private Respawn MCP tunnel client started")
                    while server.returncode is None and client.returncode is None:
                        await asyncio.sleep(2)
                finally:
                    await _stop(client)
                    await _stop(server)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Private MCP startup failed: %s", type(exc).__name__)
        await asyncio.sleep(30)


def start_tunnel():
    if os.environ.get("RESPAWN_MCP_TUNNEL_API_KEY") and os.environ.get("RESPAWN_MCP_TUNNEL_ID"):
        return asyncio.create_task(supervise())
    return None


async def stop_tunnel(task):
    if task:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
