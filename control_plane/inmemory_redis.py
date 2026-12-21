import fnmatch
import time
from collections import defaultdict
from typing import Any


class _InMemoryPipeline:
    def __init__(self, store: "InMemoryRedis"):
        self._store = store
        self._ops: list[tuple] = []

    def incrbyfloat(self, key: str, amount: float) -> "_InMemoryPipeline":
        self._ops.append(("incrbyfloat", key, amount))
        return self

    def incrby(self, key: str, amount: int) -> "_InMemoryPipeline":
        self._ops.append(("incrby", key, amount))
        return self

    def xadd(self, *_args: Any, **_kwargs: Any) -> "_InMemoryPipeline":
        return self

    def publish(self, *_args: Any, **_kwargs: Any) -> "_InMemoryPipeline":
        return self

    async def execute(self) -> list[Any]:
        results = []
        for op in self._ops:
            kind = op[0]
            if kind == "incrbyfloat":
                results.append(await self._store.incrbyfloat(op[1], op[2]))
            elif kind == "incrby":
                results.append(await self._store.incrby(op[1], op[2]))
        self._ops.clear()
        return results


class InMemoryRedis:
    """Lightweight async Redis-compatible fallback for serverless deployments without Redis."""

    def __init__(self) -> None:
        self._kv: dict[str, tuple[Any, float | None]] = {}
        self._zsets: dict[str, dict[str, float]] = defaultdict(dict)

    def _is_expired(self, key: str) -> bool:
        entry = self._kv.get(key)
        if not entry:
            return True
        _, exp = entry
        if exp is not None and time.time() > exp:
            self._kv.pop(key, None)
            return True
        return False

    async def get(self, key: str) -> str | None:
        if self._is_expired(key):
            return None
        val, _ = self._kv[key]
        return str(val)

    async def set(self, key: str, value: Any, nx: bool = False) -> bool:
        if nx and not self._is_expired(key):
            return False
        self._kv[key] = (str(value), None)
        return True

    async def setex(self, key: str, ttl_seconds: int, value: Any) -> bool:
        self._kv[key] = (str(value), time.time() + ttl_seconds)
        return True

    async def delete(self, *keys: str) -> int:
        count = 0
        for k in keys:
            if k in self._kv:
                self._kv.pop(k, None)
                count += 1
        return count

    async def mget(self, *keys: str) -> list[str | None]:
        return [await self.get(k) for k in keys]

    async def incr(self, key: str) -> int:
        return await self.incrby(key, 1)

    async def incrby(self, key: str, amount: int) -> int:
        cur = await self.get(key)
        new_val = int(float(cur)) + amount if cur is not None else amount
        exp = self._kv[key][1] if key in self._kv else None
        self._kv[key] = (str(new_val), exp)
        return new_val

    async def incrbyfloat(self, key: str, amount: float) -> float:
        cur = await self.get(key)
        new_val = float(cur) + amount if cur is not None else float(amount)
        exp = self._kv[key][1] if key in self._kv else None
        self._kv[key] = (str(new_val), exp)
        return new_val

    async def expire(self, key: str, ttl_seconds: int) -> bool:
        if key in self._kv:
            val, _ = self._kv[key]
            self._kv[key] = (val, time.time() + ttl_seconds)
            return True
        return False

    async def eval(
        self, _script: str, _numkeys: int, key: str, now_s: str, window_start_s: str, limit_s: str, member: str
    ) -> int:
        now = float(now_s)
        window_start = float(window_start_s)
        limit = int(limit_s)
        zset = self._zsets[key]
        for m in [k for k, score in zset.items() if score <= window_start]:
            del zset[m]
        if len(zset) >= limit:
            return 0
        zset[member] = now
        return 1

    def pipeline(self) -> _InMemoryPipeline:
        return _InMemoryPipeline(self)

    async def scan_iter(self, pattern: str):
        for k in list(self._kv.keys()):
            if fnmatch.fnmatch(k, pattern):
                yield k
