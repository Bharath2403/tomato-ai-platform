import hashlib
import json
from typing import Any
import redis.asyncio as aioredis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from gateway.cache.embeddings import get_embedding
from gateway.config import settings


def compute_prompt_hash(messages: list[dict[str, Any]], model: str) -> str:
    sys_parts = [str(m.get("content", "")) for m in messages if m.get("role") == "system"]
    raw = f"{model}::{'|'.join(sys_parts)}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def extract_user_query(messages: list[dict[str, Any]]) -> str:
    user_msgs = [m.get("content", "") for m in messages if m.get("role") == "user"]
    if not user_msgs:
        return ""
    last = user_msgs[-1]
    return last if isinstance(last, str) else json.dumps(last)


def is_cacheable(payload: dict[str, Any], pii_redacted: bool) -> bool:
    if pii_redacted:
        return False
    if payload.get("tools"):
        return False
    if payload.get("response_format"):
        return False
    temp = payload.get("temperature")
    if temp is not None and float(temp) > 0.3:
        return False
    return bool(extract_user_query(payload.get("messages", [])))


async def lookup_semantic_cache(
    team_id: str,
    messages: list[dict[str, Any]],
    model: str,
    redis_client: aioredis.Redis,
    db: AsyncSession,
    threshold: float | None = None,
) -> dict[str, Any] | None:
    threshold = threshold or settings.semantic_cache_threshold
    query_text = extract_user_query(messages)
    if not query_text:
        return None

    prompt_hash = compute_prompt_hash(messages, model)
    embedding = await get_embedding(query_text)
    vec_literal = "[" + ",".join(f"{x:.6f}" for x in embedding) + "]"

    sql = text("""
        SELECT response_body, 1 - (embedding <=> CAST(:vec AS vector)) AS similarity
        FROM cache_entries
        WHERE team_id = CAST(:team_id AS UUID)
          AND prompt_hash = :prompt_hash
          AND created_at > NOW() - (ttl_seconds * INTERVAL '1 second')
        ORDER BY embedding <=> CAST(:vec AS vector)
        LIMIT 1
    """)
    row = (
        await db.execute(
            sql,
            {"vec": vec_literal, "team_id": team_id, "prompt_hash": prompt_hash},
        )
    ).mappings().first()

    if row and float(row["similarity"]) >= threshold:
        await redis_client.incr("metrics:cache:hits")
        return row["response_body"]

    await redis_client.incr("metrics:cache:misses")
    return None


async def store_semantic_cache(
    team_id: str,
    messages: list[dict[str, Any]],
    model: str,
    response_body: dict[str, Any],
    ttl_seconds: int | None = None,
) -> None:
    from control_plane.database import AsyncSessionLocal

    ttl_seconds = ttl_seconds or settings.semantic_cache_ttl_seconds
    query_text = extract_user_query(messages)
    if not query_text:
        return

    prompt_hash = compute_prompt_hash(messages, model)
    embedding = await get_embedding(query_text)
    vec_literal = "[" + ",".join(f"{x:.6f}" for x in embedding) + "]"

    async with AsyncSessionLocal() as db:
        await db.execute(
            text("""
                INSERT INTO cache_entries (team_id, prompt_hash, embedding, request_text, response_body, ttl_seconds)
                VALUES (CAST(:team_id AS UUID), :prompt_hash, CAST(:vec AS vector), :request_text, CAST(:resp AS jsonb), :ttl)
            """),
            {
                "team_id": team_id,
                "prompt_hash": prompt_hash,
                "vec": vec_literal,
                "request_text": query_text,
                "resp": json.dumps(response_body),
                "ttl": ttl_seconds,
            },
        )
        await db.commit()
