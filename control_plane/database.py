from collections.abc import AsyncIterator
from pathlib import Path
import redis.asyncio as aioredis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from gateway.config import settings

engine = create_async_engine(settings.database_url, pool_size=20, max_overflow=20, pool_pre_ping=True)
AsyncSessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

redis_pool = aioredis.from_url(settings.redis_url, decode_responses=False)


async def ensure_schema_initialized() -> None:
    """Idempotently run db/init.sql on startup so no manual SQL Editor step is needed."""
    init_path = Path(__file__).resolve().parent.parent / "db" / "init.sql"
    if not init_path.exists():
        return
    sql_script = init_path.read_text(encoding="utf-8")
    async with engine.begin() as conn:
        raw_conn = await conn.get_raw_connection()
        await raw_conn.driver_connection.execute(sql_script)


async def get_db() -> AsyncIterator[AsyncSession]:
    async with AsyncSessionLocal() as session:
        yield session


def get_redis() -> aioredis.Redis:
    return redis_pool
