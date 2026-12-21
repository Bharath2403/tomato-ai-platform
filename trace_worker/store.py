from typing import Any
from sqlalchemy import text
from control_plane.database import AsyncSessionLocal


async def insert_traces_batch(traces: list[dict[str, Any]]) -> None:
    if not traces:
        return
    sql = text("""
        INSERT INTO traces (
            request_id, team_id, route, routing_policy, provider, model,
            tokens_in, tokens_out, cost_inr, latency_ms, gateway_overhead_ms,
            cache_hit, fallback_used, pii_redacted, ab_variant, status, error_message
        ) VALUES (
            :request_id, CAST(:team_id AS UUID), :route, :routing_policy, :provider, :model,
            :tokens_in, :tokens_out, :cost_inr, :latency_ms, :gateway_overhead_ms,
            :cache_hit, :fallback_used, :pii_redacted, :ab_variant, :status, :error_message
        )
    """)
    async with AsyncSessionLocal() as db:
        for t in traces:
            await db.execute(
                sql,
                {
                    "request_id": t.get("request_id", ""),
                    "team_id": t.get("team_id"),
                    "route": t.get("route", "/v1/chat/completions"),
                    "routing_policy": t.get("routing_policy"),
                    "provider": t.get("provider"),
                    "model": t.get("model"),
                    "tokens_in": int(t.get("tokens_in", 0)),
                    "tokens_out": int(t.get("tokens_out", 0)),
                    "cost_inr": float(t.get("cost_inr", 0.0)),
                    "latency_ms": int(t.get("latency_ms", 0)),
                    "gateway_overhead_ms": int(t.get("gateway_overhead_ms", 0)),
                    "cache_hit": bool(t.get("cache_hit", False)),
                    "fallback_used": bool(t.get("fallback_used", False)),
                    "pii_redacted": bool(t.get("pii_redacted", False)),
                    "ab_variant": t.get("ab_variant"),
                    "status": t.get("status", "success"),
                    "error_message": t.get("error_message"),
                },
            )
        await db.commit()
