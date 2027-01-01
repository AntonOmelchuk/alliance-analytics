import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from firebase_admin import db

from app import __version__
from app.api.routers import (
    activity,
    analytics,
    auth,
    gvg_setup,
    health,
    ig_analytics,
    iron_gates,
    loot,
    loot_admin,
    loot_policy,
    loot_weighted,
    ocr,
    players,
    proof,
    push,
    schedule_discord,
)
from app.api.routers import diagnostics as diagnostic_routes
from app.core.config import settings
from app.core.firebase import init_firebase
from app.core.logging import setup_logging
from app.core.loot_restore_once import restore_if_requested
from app.core.mcp_tunnel import start_tunnel, stop_tunnel
from app.core.web_origins import DEV_ORIGIN
from app.services import activity as client_activity
from app.services import dashboard
from app.services.api_totals import ApiTotals, CountApiResponses
from app.services.diagnostics import diagnostics
from app.services.push_worker import check_and_send_push_notifications

setup_logging(settings.log_level)

scheduler = AsyncIOScheduler()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_firebase()
    scheduler.add_job(check_and_send_push_notifications, "interval", minutes=1)
    scheduler.add_job(diagnostics.flush, "interval", minutes=1, args=[db.reference])
    scheduler.add_job(
        diagnostics.prune, "interval", hours=6, args=[db.reference], next_run_time=datetime.now(UTC)
    )
    scheduler.add_job(
        client_activity.prune_inactive, "interval", hours=6, next_run_time=datetime.now(UTC)
    )
    for cache, configured in (
        (dashboard.points, settings.sheet_csv_url and settings.time_series_csv_url),
        (dashboard.epics, settings.epic_csv_url),
    ):
        if configured:
            scheduler.add_job(
                cache.warm,
                "interval",
                seconds=dashboard.WARM_CHECK_SECONDS,
                next_run_time=datetime.now(UTC),
                coalesce=True,
                max_instances=1,
            )
    scheduler.start()
    tunnel = start_tunnel()
    recovery = asyncio.create_task(asyncio.to_thread(restore_if_requested))
    try:
        yield
    finally:
        await stop_tunnel(tunnel)
        await recovery
        scheduler.shutdown()
        diagnostics.flush(db.reference)


app = FastAPI(
    title=settings.app_name,
    version=__version__,
    description="Alliance analytics, Iron Gates dashboards, push alerts, and roster APIs.",
    lifespan=lifespan,
)

app.state.api_totals = ApiTotals()
app.add_middleware(CountApiResponses, totals=app.state.api_totals)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[*settings.cors_origins, DEV_ORIGIN],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(activity.router)
app.include_router(diagnostic_routes.router)
app.include_router(loot.router)
app.include_router(loot_admin.router)
app.include_router(analytics.router)
app.include_router(push.router)
app.include_router(auth.router)
app.include_router(players.router)
app.include_router(ocr.router)
app.include_router(proof.router)
app.include_router(iron_gates.router)
app.include_router(ig_analytics.router)
app.include_router(gvg_setup.router)
app.include_router(schedule_discord.router)
app.include_router(loot_policy.router)
app.include_router(loot_weighted.router)
