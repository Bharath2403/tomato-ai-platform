import asyncio
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
import redis.asyncio as aioredis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from control_plane.database import get_db, get_redis
from gateway.providers.registry import list_provider_names
from gateway.routing.circuit_breaker import CircuitBreaker
from gateway.tracing.emitter import TRACE_PUBSUB_CHANNEL

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/metrics")
async def get_metrics(
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
):
    summary = (
        await db.execute(
            text("""
                SELECT
                    COUNT(*)::int AS total_requests,
                    COALESCE(SUM(CASE WHEN status = 'error' THEN 1 ELSE 0 END), 0)::int AS error_count,
                    COALESCE(SUM(CASE WHEN cache_hit THEN 1 ELSE 0 END), 0)::int AS cache_hits,
                    COALESCE(SUM(cost_inr), 0)::float AS total_spend_inr,
                    COALESCE(PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY latency_ms), 0)::int AS p50_latency_ms,
                    COALESCE(PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY latency_ms), 0)::int AS p95_latency_ms
                FROM traces
                WHERE created_at > NOW() - INTERVAL '24 hours'
            """)
        )
    ).mappings().first()

    spend_by_team = (
        await db.execute(
            text("""
                SELECT t.name AS team_name, t.routing_policy,
                       t.spent_inr::float AS spent_inr, t.budget_inr::float AS budget_inr,
                       COUNT(tr.id)::int AS requests
                FROM teams t
                LEFT JOIN traces tr ON tr.team_id = t.id AND tr.created_at > NOW() - INTERVAL '24 hours'
                GROUP BY t.id, t.name, t.routing_policy, t.spent_inr, t.budget_inr
                ORDER BY t.spent_inr DESC
            """)
        )
    ).mappings().all()

    recent_traces = (
        await db.execute(
            text("""
                SELECT tr.request_id, COALESCE(t.name, 'unknown') AS team_name,
                       tr.provider, tr.model, tr.tokens_in, tr.tokens_out,
                       tr.cost_inr::float, tr.latency_ms, tr.gateway_overhead_ms,
                       tr.cache_hit, tr.fallback_used, tr.pii_redacted, tr.ab_variant,
                       tr.status, tr.created_at
                FROM traces tr
                LEFT JOIN teams t ON t.id = tr.team_id
                ORDER BY tr.created_at DESC
                LIMIT 25
            """)
        )
    ).mappings().all()

    cb = CircuitBreaker(redis_client)
    provider_health = {p: await cb.get_state(p) for p in list_provider_names()}

    total_req = summary["total_requests"] or 0
    error_rate = round((summary["error_count"] / total_req) * 100, 2) if total_req else 0.0
    cache_hit_rate = round((summary["cache_hits"] / total_req) * 100, 2) if total_req else 0.0

    return {
        "summary": {
            **dict(summary),
            "error_rate_pct": error_rate,
            "cache_hit_rate_pct": cache_hit_rate,
        },
        "spend_by_team": [dict(r) for r in spend_by_team],
        "recent_traces": [dict(r) for r in recent_traces],
        "provider_health": provider_health,
    }


@router.get("/stream")
async def stream_live_traces(redis_client: aioredis.Redis = Depends(get_redis)):
    if not hasattr(redis_client, "pubsub"):
        async def _heartbeat_only():
            while True:
                yield ": heartbeat\n\n"
                await asyncio.sleep(2.0)

        return StreamingResponse(_heartbeat_only(), media_type="text/event-stream")

    pubsub = redis_client.pubsub()
    await pubsub.subscribe(TRACE_PUBSUB_CHANNEL)

    async def event_generator():
        try:
            while True:
                msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
                if msg and msg.get("data"):
                    data = msg["data"]
                    if isinstance(data, bytes):
                        data = data.decode("utf-8")
                    yield f"data: {data}\n\n"
                else:
                    yield ": heartbeat\n\n"
                await asyncio.sleep(0.2)
        finally:
            await pubsub.unsubscribe(TRACE_PUBSUB_CHANNEL)
            await pubsub.close()

    return StreamingResponse(event_generator(), media_type="text/event-stream")
