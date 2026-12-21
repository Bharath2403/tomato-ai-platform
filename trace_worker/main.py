import asyncio
import json
import redis.asyncio as aioredis

from gateway.config import settings
from gateway.tracing.emitter import TRACE_STREAM_KEY
from trace_worker.store import insert_traces_batch

CONSUMER_GROUP = "trace_persisters"
CONSUMER_NAME = "worker-1"


async def run_worker() -> None:
    redis_client = aioredis.from_url(settings.redis_url, decode_responses=True)
    try:
        await redis_client.xgroup_create(TRACE_STREAM_KEY, CONSUMER_GROUP, id="0", mkstream=True)
    except Exception:
        pass  # Group already exists

    print("Tomato Trace Worker listening on Redis Stream:", TRACE_STREAM_KEY)
    while True:
        try:
            entries = await redis_client.xreadgroup(
                CONSUMER_GROUP,
                CONSUMER_NAME,
                {TRACE_STREAM_KEY: ">"},
                count=50,
                block=2000,
            )
            if not entries:
                continue

            batch = []
            ack_ids = []
            for _, messages in entries:
                for msg_id, fields in messages:
                    ack_ids.append(msg_id)
                    raw = fields.get("data")
                    if raw:
                        batch.append(json.loads(raw))

            if batch:
                await insert_traces_batch(batch)
            if ack_ids:
                await redis_client.xack(TRACE_STREAM_KEY, CONSUMER_GROUP, *ack_ids)
        except Exception as exc:
            print(f"Trace worker error: {exc}")
            await asyncio.sleep(1.0)


if __name__ == "__main__":
    asyncio.run(run_worker())
