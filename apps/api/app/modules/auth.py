import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import InvalidTokenError
from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_session
from app.core.models import RefreshToken, User

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
password_hasher = PasswordHasher()
dummy_password_hash = password_hasher.hash(secrets.token_urlsafe(32))
bearer = HTTPBearer(auto_error=False)
Session = Annotated[AsyncSession, Depends(get_session)]
REFRESH_SECONDS = 7 * 24 * 60 * 60


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=1024)


class AccessResponse(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    access_token: str
    token_type: str = "bearer"


def _secret() -> str:
    if len(settings.jwt_secret.encode()) < 32:
        raise HTTPException(status_code=503, detail="JWT_SECRET must be at least 32 bytes")
    return settings.jwt_secret


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def access_token(user_id: UUID) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=15), "type": "access"},
        _secret(),
        algorithm="HS256",
    )


async def current_user(
    session: Session,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise unauthorized
    try:
        payload = jwt.decode(
            credentials.credentials,
            _secret(),
            algorithms=["HS256"],
            options={"require": ["sub", "exp", "iat", "type"]},
        )
        if payload["type"] != "access":
            raise unauthorized
        user_id = UUID(payload["sub"])
    except (InvalidTokenError, ValueError, TypeError, KeyError) as exc:
        raise unauthorized from exc
    user = await session.get(User, user_id)
    if user is None or not user.is_active:
        raise unauthorized
    return user


async def check_login_rate(request: Request, login: LoginRequest) -> None:
    ip = request.client.host if request.client else "unknown"
    keys = [
        "login:ip:" + hash_token(ip),
        "login:identity:" + hash_token(f"{ip}:{login.email.strip().lower()}"),
    ]
    try:
        async with Redis.from_url(settings.redis_url, decode_responses=True) as redis:
            async with redis.pipeline(transaction=True) as pipe:
                for key in keys:
                    pipe.incr(key)
                    pipe.expire(key, 900)
                result = await pipe.execute()
    except RedisError as exc:
        raise HTTPException(status_code=503, detail="Login rate limiter unavailable") from exc
    if int(result[0]) > 50 or int(result[2]) > 10:
        raise HTTPException(status_code=429, detail="Too many login attempts")


def _check_origin(request: Request) -> None:
    if request.headers.get("origin") not in settings.cors_origins:
        raise HTTPException(status_code=403, detail="Origin not allowed")


def _set_cookies(response: Response, token: str, csrf: str) -> None:
    response.set_cookie(
        "refresh_token",
        token,
        max_age=REFRESH_SECONDS,
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite="strict",
        path="/api/v1/auth",
    )
    response.set_cookie(
        "csrf_token",
        csrf,
        max_age=REFRESH_SECONDS,
        secure=settings.auth_cookie_secure,
        samesite="strict",
        path="/",
    )


def _clear_cookies(response: Response) -> None:
    response.delete_cookie("refresh_token", path="/api/v1/auth")
    response.delete_cookie("csrf_token", path="/")


async def _issue_session(session: AsyncSession, user: User, response: Response) -> AccessResponse:
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    session.add(
        RefreshToken(
            token_hash=hash_token(token),
            csrf_hash=hash_token(csrf),
            user_id=user.id,
            expires_at=datetime.now(UTC) + timedelta(seconds=REFRESH_SECONDS),
        )
    )
    result = AccessResponse(access_token=access_token(user.id))
    await session.commit()
    _set_cookies(response, token, csrf)
    return result


@router.post("/login", response_model=AccessResponse)
async def login(
    login: LoginRequest,
    request: Request,
    response: Response,
    session: Session,
    _: Annotated[None, Depends(check_login_rate)],
) -> AccessResponse:
    _check_origin(request)
    user = (
        await session.execute(select(User).where(User.email == login.email.strip().lower()))
    ).scalar_one_or_none()
    stored_hash = user.password_hash if user is not None else dummy_password_hash
    valid_password = await run_in_threadpool(verify_password, login.password, stored_hash)
    if user is None or not user.is_active or not valid_password:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    return await _issue_session(session, user, response)


async def _get_refresh(
    request: Request, session: AsyncSession, csrf_header: str | None
) -> RefreshToken:
    _check_origin(request)
    token = request.cookies.get("refresh_token")
    csrf_cookie = request.cookies.get("csrf_token")
    if (
        not token
        or not csrf_cookie
        or not csrf_header
        or not secrets.compare_digest(csrf_cookie, csrf_header)
    ):
        raise HTTPException(status_code=403, detail="Invalid CSRF token")
    record = (
        await session.execute(
            select(RefreshToken)
            .where(RefreshToken.token_hash == hash_token(token))
            .with_for_update()
        )
    ).scalar_one_or_none()
    if (
        record is None
        or record.revoked_at is not None
        or record.expires_at <= datetime.now(UTC)
        or not secrets.compare_digest(record.csrf_hash, hash_token(csrf_header))
    ):
        raise HTTPException(status_code=401, detail="Invalid session")
    return record


@router.post("/refresh", response_model=AccessResponse)
async def refresh(
    request: Request,
    response: Response,
    session: Session,
    csrf: Annotated[str | None, Header(alias="X-CSRF-Token")] = None,
) -> AccessResponse:
    record = await _get_refresh(request, session, csrf)
    user = await session.get(User, record.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid session")
    record.revoked_at = datetime.now(UTC)
    return await _issue_session(session, user, response)


@router.post("/logout", status_code=204)
async def logout(
    request: Request,
    response: Response,
    session: Session,
    csrf: Annotated[str | None, Header(alias="X-CSRF-Token")] = None,
) -> None:
    record = await _get_refresh(request, session, csrf)
    record.revoked_at = datetime.now(UTC)
    await session.commit()
    _clear_cookies(response)
