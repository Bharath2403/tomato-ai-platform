import time
import uuid
from fastapi import HTTPException
import redis.asyncio as aioredis

RATE_LIMIT_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window_start = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local member = ARGV[4]

redis.call('ZREMRANGEBYSCORE', key, 0, window_start)
local count = redis.call('ZCARD', key)
if count >= limit then
    return 0
end
redis.call('ZADD', key, now, member)
redis.call('EXPIRE', key, 65)
return 1
"""


async def check_rate_limit(
    redis_client: aioredis.Redis,
    key_identifier: str,
    rpm_limit: int,
) -> None:
    """Atomic sliding-window per-minute rate limiter; rejected requests do not consume slots."""
    now = time.time()
    window_start = now - 60.0
    redis_key = f"ratelimit:rpm:{key_identifier}"
    member = f"{now}:{uuid.uuid4().hex[:8]}"

    allowed = await redis_client.eval(
        RATE_LIMIT_LUA,
        1,
        redis_key,
        str(now),
        str(window_start),
        str(rpm_limit),
        member,
    )

    if not allowed:
        raise HTTPException(
            status_code=429,
            detail={
                "error": {
                    "message": f"Rate limit exceeded ({rpm_limit} requests per minute).",
                    "type": "rate_limit_exceeded",
                    "code": "rate_limit_exceeded",
                }
            },
        )
