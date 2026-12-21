from collections.abc import AsyncIterator
import os
from pathlib import Path
import redis.asyncio as aioredis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from control_plane.inmemory_redis import InMemoryRedis
from gateway.config import settings

engine = create_async_engine(settings.database_url, pool_size=20, max_overflow=20, pool_pre_ping=True)
AsyncSessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

_raw_redis_url = os.getenv("REDIS_URL", "")
if not _raw_redis_url or (os.getenv("VERCEL") == "1" and "localhost" in _raw_redis_url):
    redis_pool: aioredis.Redis | InMemoryRedis = InMemoryRedis()
else:
    redis_pool = aioredis.from_url(_raw_redis_url, decode_responses=False)

_schema_ready = False


async def ensure_schema_initialized() -> None:
    """Idempotently run db/init.sql once per process so Vercel/serverless never misses schema."""
    global _schema_ready
    if _schema_ready:
        return
    init_path = Path(__file__).resolve().parent.parent / "db" / "init.sql"
    if not init_path.exists():
        return
    sql_script = init_path.read_text(encoding="utf-8")
    async with engine.begin() as conn:
        raw_conn = await conn.get_raw_connection()
        await raw_conn.driver_connection.execute(sql_script)
    _schema_ready = True


async def get_db() -> AsyncIterator[AsyncSession]:
    await ensure_schema_initialized()
    async with AsyncSessionLocal() as session:
        yield session


def get_redis() -> aioredis.Redis:
    return redis_pool
