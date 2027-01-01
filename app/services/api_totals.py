"""Process-wide API counters. No per-request entries, client fields or database writes."""

import time
from threading import Lock

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.services.diagnostics import diagnostics


class ApiTotals:
    def __init__(self) -> None:
        self._since = int(time.time())
        self._requests = 0
        self._errors = 0
        self._lock = Lock()

    def record(self, status: int) -> None:
        with self._lock:
            self._requests += 1
            if 500 <= status < 600:
                self._errors += 1

    def snapshot(self) -> dict[str, int]:
        with self._lock:
            return {"since": self._since, "requests": self._requests, "serverErrors": self._errors}


class CountApiResponses:
    def __init__(self, app: ASGIApp, totals: ApiTotals) -> None:
        self.app = app
        self.totals = totals

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        if (
            scope["type"] != "http"
            or scope["method"] == "OPTIONS"
            or not path.startswith("/api/")
            or path.rstrip("/") == "/api/ping"
            or path.startswith("/api/system/")
        ):
            await self.app(scope, receive, send)
            return

        started = False

        def record(status: int) -> None:
            self.totals.record(status)
            diagnostics.api_error(getattr(scope.get("route"), "path", None), status)

        async def observe(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                record(message["status"])
            await send(message)

        try:
            await self.app(scope, receive, observe)
        except Exception:
            # The outer server error middleware produces a 500 for unhandled errors.
            if not started:
                record(500)
            raise
