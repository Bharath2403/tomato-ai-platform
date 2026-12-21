import hashlib
import json
from typing import Any
from fastapi import HTTPException
import redis.asyncio as aioredis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


async def authenticate_api_key(
    auth_header: str | None,
    redis_client: aioredis.Redis,
    db: AsyncSession,
) -> dict[str, Any]:
    if not auth_header or not auth_header.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid Authorization: Bearer <key> header")

    raw_key = auth_header.split(" ", 1)[1].strip()
    if not raw_key:
        raise HTTPException(status_code=401, detail="Empty API key")

    key_hash = hash_api_key(raw_key)
    cache_key = f"auth:key:{key_hash}"
    cached = await redis_client.get(cache_key)
    if cached:
        data = json.loads(cached)
        if not data.get("is_active", True):
            raise HTTPException(status_code=401, detail="API key is inactive")
        return data

    query = text("""
        SELECT t.id::text AS team_id, t.name AS team_name, t.routing_policy,
               t.budget_inr::float AS budget_inr, t.spent_inr::float AS spent_inr,
               t.token_budget, t.tokens_used, t.rpm_limit, t.blocked_topics,
               t.ab_test_config, k.is_active
        FROM api_keys k
        JOIN teams t ON t.id = k.team_id
        WHERE k.key_hash = :key_hash
        LIMIT 1
    """)
    row = (await db.execute(query, {"key_hash": key_hash})).mappings().first()
    if not row:
        raise HTTPException(status_code=401, detail="Invalid API key")

    team_data = dict(row)
    if not team_data.get("is_active", True):
        raise HTTPException(status_code=401, detail="API key is inactive")

    await redis_client.setex(cache_key, 30, json.dumps(team_data))
    return team_data
