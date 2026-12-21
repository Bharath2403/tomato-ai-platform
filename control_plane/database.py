from collections.abc import AsyncIterator
import os
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse
import redis.asyncio as aioredis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from control_plane.inmemory_redis import InMemoryRedis
from gateway.config import settings


def _normalize_asyncpg_url(raw_url: str) -> tuple[str, dict]:
    """Convert standard postgresql://?sslmode=require URLs into asyncpg-compatible URL + connect_args."""
    url = raw_url.strip()
    if url.startswith("postgresql://"):
        url = "postgresql+asyncpg://" + url[len("postgresql://"):]
    elif url.startswith("postgres://"):
        url = "postgresql+asyncpg://" + url[len("postgres://"):]

    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    needs_ssl = "sslmode" in qs or "ssl" in qs or "neon.tech" in (parsed.hostname or "")
    qs.pop("sslmode", None)
    qs.pop("channel_binding", None)
    qs.pop("ssl", None)

    clean_query = urlencode({k: v[0] for k, v in qs.items()})
    clean_url = urlunparse(parsed._replace(query=clean_query))
    connect_args = {"ssl": "require"} if needs_ssl else {}
    return clean_url, connect_args


_db_url, _db_connect_args = _normalize_asyncpg_url(settings.database_url)
engine = create_async_engine(
    _db_url,
    connect_args=_db_connect_args,
    pool_size=20,
    max_overflow=20,
    pool_pre_ping=True,
)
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
