import redis.asyncio as redis
from sqlalchemy import text

from app.core.config import settings
from app.core.database import SessionFactory


async def get_database_status() -> str:
    try:
        async with SessionFactory() as session:
            await session.execute(text("SELECT 1"))
        return "ok"
    except Exception:
        return "unavailable"


async def get_redis_status() -> str:
    client = redis.from_url(settings.redis_url)  # type: ignore[no-untyped-call]
    try:
        await client.ping()
        return "ok"
    except Exception:
        return "unavailable"
    finally:
        await client.aclose()
