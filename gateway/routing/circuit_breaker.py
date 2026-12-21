import time
import redis.asyncio as aioredis

from gateway.config import settings


class CircuitBreaker:
    """Redis-backed per-provider circuit breaker: CLOSED -> OPEN -> HALF_OPEN."""

    def __init__(self, redis_client: aioredis.Redis):
        self.redis = redis_client
        self.threshold = settings.circuit_breaker_threshold
        self.window = settings.circuit_breaker_window_seconds
        self.cooldown = settings.circuit_breaker_cooldown_seconds

    async def get_state(self, provider: str) -> str:
        state = await self.redis.get(f"cb:{provider}:state")
        if not state:
            return "closed"
        state_str = state.decode() if isinstance(state, bytes) else state
        if state_str == "open":
            open_at_raw = await self.redis.get(f"cb:{provider}:open_at")
            open_at = float(open_at_raw) if open_at_raw else 0.0
            if time.time() - open_at >= self.cooldown:
                await self.redis.set(f"cb:{provider}:state", "half_open")
                return "half_open"
        return state_str

    async def is_available(self, provider: str) -> bool:
        state = await self.get_state(provider)
        return state in ("closed", "half_open")

    async def record_success(self, provider: str) -> None:
        await self.redis.delete(f"cb:{provider}:failures", f"cb:{provider}:open_at")
        await self.redis.set(f"cb:{provider}:state", "closed")

    async def record_failure(self, provider: str) -> str:
        state = await self.get_state(provider)
        if state == "half_open":
            await self.redis.set(f"cb:{provider}:state", "open")
            await self.redis.set(f"cb:{provider}:open_at", str(time.time()))
            return "open"

        key = f"cb:{provider}:failures"
        count = await self.redis.incr(key)
        if count == 1:
            await self.redis.expire(key, self.window)
        if count >= self.threshold:
            await self.redis.set(f"cb:{provider}:state", "open")
            await self.redis.set(f"cb:{provider}:open_at", str(time.time()))
            return "open"
        return "closed"
