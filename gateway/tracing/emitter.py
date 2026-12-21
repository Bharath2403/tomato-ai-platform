import json
from datetime import datetime, timezone
from typing import Any
import redis.asyncio as aioredis

TRACE_STREAM_KEY = "tomato:traces"
TRACE_PUBSUB_CHANNEL = "tomato:live_traces"


async def emit_trace(redis_client: aioredis.Redis, trace_data: dict[str, Any]) -> None:
    """Non-blocking push to Redis Stream for async persistence + Pub/Sub for live dashboard."""
    payload = {
        **trace_data,
        "created_at": trace_data.get("created_at") or datetime.now(timezone.utc).isoformat(),
    }
    serialized = json.dumps(payload)
    pipe = redis_client.pipeline()
    pipe.xadd(TRACE_STREAM_KEY, {"data": serialized}, maxlen=50000, approximate=True)
    pipe.publish(TRACE_PUBSUB_CHANNEL, serialized)
    await pipe.execute()
