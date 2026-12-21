import asyncio
import os
import statistics
import sys
import time
import httpx

GATEWAY_URL = os.getenv("GATEWAY_PUBLIC_URL", "http://localhost:8000")
CONCURRENCY = 50


async def single_stream(client: httpx.AsyncClient, api_key: str, idx: int) -> tuple[float, float]:
    t0 = time.perf_counter()
    first_byte_ms = 0.0
    overhead_ms = 0.0
    async with client.stream(
        "POST",
        f"{GATEWAY_URL}/v1/chat/completions",
        headers={"Authorization": f"Bearer {api_key}"},
        json={
            "model": "auto",
            "stream": True,
            "messages": [{"role": "user", "content": f"Say hello #{idx} in 5 words."}],
        },
    ) as resp:
        overhead_ms = float(resp.headers.get("X-Tomato-Overhead-Ms", 0.0))
        async for _ in resp.aiter_lines():
            if first_byte_ms == 0.0:
                first_byte_ms = (time.perf_counter() - t0) * 1000
                break
    return first_byte_ms, overhead_ms


async def main(api_key: str) -> None:
    async with httpx.AsyncClient(timeout=60.0) as client:
        tasks = [single_stream(client, api_key, i) for i in range(CONCURRENCY)]
        results = await asyncio.gather(*tasks, return_exceptions=True)

    valid = [r for r in results if isinstance(r, tuple)]
    errors = len(results) - len(valid)
    ttfc = sorted(r[0] for r in valid)
    overheads = sorted(r[1] for r in valid)

    ttfc_p50 = statistics.median(ttfc) if ttfc else 0
    ttfc_p95 = ttfc[int(len(ttfc) * 0.95) - 1] if ttfc else 0
    oh_p50 = statistics.median(overheads) if overheads else 0
    oh_p95 = overheads[int(len(overheads) * 0.95) - 1] if overheads else 0

    print(f"Concurrency: {CONCURRENCY} | Success: {len(valid)} | Errors: {errors}")
    print(f"Gateway Overhead p50: {oh_p50:.1f} ms | p95: {oh_p95:.1f} ms (target < 50 ms)")
    print(f"Time-to-First-Chunk (incl. provider) p50: {ttfc_p50:.1f} ms | p95: {ttfc_p95:.1f} ms")


if __name__ == "__main__":
    key = os.getenv("TOMATO_TEST_KEY") or (sys.argv[1] if len(sys.argv) > 1 else "")
    if not key:
        print("Usage: python -m tests.load_test <api_key>")
        sys.exit(1)
    asyncio.run(main(key))
