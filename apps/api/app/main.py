from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.core.database import engine
from app.core.health import get_database_status, get_redis_status
from app.modules.asset_api import router as asset_router
from app.modules.auth import router as auth_router
from app.modules.channel_api import router as channel_router
from app.modules.channel_service import Conflict, InvalidInput
from app.modules.channels import ChannelForbidden, ChannelNotFound
from app.modules.content_api import router as content_router
from app.modules.video_api import router as video_router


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
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)
app.include_router(auth_router)
# Project routes must precede the generic channel resource routes.
app.include_router(content_router)
app.include_router(channel_router)
app.include_router(asset_router)
app.include_router(video_router)


@app.exception_handler(ChannelNotFound)
async def channel_not_found(_: Request, __: ChannelNotFound) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": "Channel or resource not found"})


@app.exception_handler(ChannelForbidden)
async def channel_forbidden(_: Request, __: ChannelForbidden) -> JSONResponse:
    return JSONResponse(status_code=403, content={"detail": "Insufficient channel role"})


@app.exception_handler(Conflict)
@app.exception_handler(IntegrityError)
async def channel_conflict(_: Request, __: Exception) -> JSONResponse:
    detail = str(__) if isinstance(__, Conflict) and str(__) else "Data conflict"
    return JSONResponse(status_code=409, content={"detail": detail})


@app.exception_handler(InvalidInput)
async def invalid_channel_input(_: Request, exc: InvalidInput) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.exception_handler(ValidationError)
async def invalid_model(_: Request, exc: ValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "detail": exc.errors(include_url=False, include_context=False, include_input=False)
        },
    )


@app.exception_handler(RequestValidationError)
async def invalid_request(_: Request, exc: RequestValidationError) -> JSONResponse:
    errors = [
        {key: error[key] for key in ("type", "loc", "msg") if key in error}
        for error in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": errors})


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
