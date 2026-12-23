from contextlib import asynccontextmanager

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.routers import schedule_discord
from app.api.routers import (
    analytics,
    auth,
    gvg_setup,
    health,
    ig_analytics,
    iron_gates,
    ocr,
    players,
    proof,
    push,
)
from app.core.config import settings
from app.core.firebase import init_firebase
from app.core.logging import setup_logging
from app.core.web_origins import DEV_ORIGIN
from app.services.push_worker import check_and_send_push_notifications

setup_logging(settings.log_level)

scheduler = AsyncIOScheduler()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_firebase()
    scheduler.add_job(check_and_send_push_notifications, "interval", minutes=1)
    scheduler.start()
    yield
    scheduler.shutdown()


app = FastAPI(
    title=settings.app_name,
    version=__version__,
    description="Alliance analytics, Iron Gates dashboards, push alerts, and roster APIs.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[*settings.cors_origins, DEV_ORIGIN],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

app.include_router(health.router)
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
