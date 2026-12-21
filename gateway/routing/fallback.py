import asyncio
from collections.abc import AsyncIterator
from typing import Any

from gateway.providers.base import ProviderError
from gateway.providers.registry import get_provider
from gateway.routing.circuit_breaker import CircuitBreaker

RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


def parse_chaos_provider(chaos_header: str | None) -> str | None:
    if not chaos_header:
        return None
    for part in chaos_header.split(","):
        part = part.strip()
        if part.startswith("fail-provider="):
            return part.split("=", 1)[1].strip()
    return None


async def execute_with_fallback(
    candidates: list[tuple[str, str]],
    payload: dict[str, Any],
    circuit_breaker: CircuitBreaker,
    chaos_fail_provider: str | None = None,
    max_retries_per_provider: int = 1,
) -> tuple[dict[str, Any], str, str, bool]:
    """Try candidate providers with retries, backoff, chaos simulation, and circuit breaker."""
    last_error: Exception | None = None
    errors: list[str] = []
    fallback_used = False

    for idx, (provider_name, model) in enumerate(candidates):
        if idx > 0:
            fallback_used = True

        if chaos_fail_provider and provider_name == chaos_fail_provider:
            last_error = ProviderError(provider_name, 503, f"Chaos simulated failure for {provider_name}")
            errors.append(f"{provider_name}: chaos")
            continue

        if not await circuit_breaker.is_available(provider_name):
            last_error = ProviderError(provider_name, 503, f"Circuit breaker OPEN for {provider_name}")
            errors.append(f"{provider_name}: circuit_open")
            continue

        provider = get_provider(provider_name)
        if not provider:
            continue

        for attempt in range(max_retries_per_provider + 1):
            try:
                result = await provider.chat_completion(payload, model)
                await circuit_breaker.record_success(provider_name)
                return result, provider_name, model, fallback_used
            except ProviderError as exc:
                last_error = exc
                errors.append(f"{provider_name}({model})[{exc.status_code}]: {exc.message[:120]}")
                if exc.status_code in RETRYABLE_STATUS_CODES:
                    await circuit_breaker.record_failure(provider_name)
                    if attempt < max_retries_per_provider:
                        await asyncio.sleep(0.15 * (2**attempt))
                        continue
                break

    raise ProviderError("gateway", 503, " | ".join(errors) if errors else str(last_error or "All providers unavailable"))


async def stream_with_fallback(
    candidates: list[tuple[str, str]],
    payload: dict[str, Any],
    circuit_breaker: CircuitBreaker,
    chaos_fail_provider: str | None = None,
) -> tuple[AsyncIterator[bytes], str, str, bool]:
    """Select first healthy provider for streaming; fall back before first chunk if needed."""
    last_error: Exception | None = None
    fallback_used = False

    for idx, (provider_name, model) in enumerate(candidates):
        if idx > 0:
            fallback_used = True

        if chaos_fail_provider and provider_name == chaos_fail_provider:
            last_error = ProviderError(provider_name, 503, f"Chaos simulated failure for {provider_name}")
            continue

        if not await circuit_breaker.is_available(provider_name):
            last_error = ProviderError(provider_name, 503, f"Circuit breaker OPEN for {provider_name}")
            continue

        provider = get_provider(provider_name)
        if not provider:
            continue

        try:
            stream_iter = provider.stream_chat_completion(payload, model)
            first_chunk = await stream_iter.__anext__()

            async def _chained_stream() -> AsyncIterator[bytes]:
                yield first_chunk
                async for chunk in stream_iter:
                    yield chunk

            await circuit_breaker.record_success(provider_name)
            return _chained_stream(), provider_name, model, fallback_used
        except StopAsyncIteration:
            continue
        except ProviderError as exc:
            last_error = exc
            await circuit_breaker.record_failure(provider_name)
            continue

    raise last_error or ProviderError("gateway", 503, "All providers unavailable for streaming")
