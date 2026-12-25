from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.database import engine
from app.core.health import get_database_status, get_redis_status


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    await engine.dispose()


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:4173", "http://127.0.0.1:4173"],
    allow_credentials=False,
    allow_methods=["GET", "OPTIONS"],
    allow_headers=["*"],
)


@app.get("/health/live")
async def health_live() -> dict[str, str]:
    return {"status": "ok", "database": "ok", "redis": "ok"}


@app.get("/health/ready")
async def health_ready() -> dict[str, str]:
    database = await get_database_status()
    redis_status = await get_redis_status()
    return {
        "status": "ok" if database == "ok" and redis_status == "ok" else "degraded",
        "database": database,
        "redis": redis_status,
    }
