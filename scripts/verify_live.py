"""End-to-end live verification script for M6 (Evals), M8 (Refund Agent), and G2 (50-stream load test)."""
import asyncio
import os
import statistics
import sys
import time
import httpx

BASE_URL = os.getenv("GATEWAY_PUBLIC_URL", "https://tomato-ai-platform.vercel.app").rstrip("/")


async def run_verification() -> None:
    async with httpx.AsyncClient(timeout=60.0) as client:
        # 1. Create fresh eval team
        print("1. Creating eval team...")
        r = await client.post(
            f"{BASE_URL}/api/eval/team",
            json={"rpm": 200, "budget_inr": 100.0, "blocked_topics": ["politics"]},
        )
        r.raise_for_status()
        api_key = r.json()["api_key"]
        print(f"   API Key: {api_key}")

        # 2. M6: Ensure prompt v1/v2 + dataset exist and trigger eval
        print("2. Running M6 Prompt Eval (v1 vs v2)...")
        await client.post(
            f"{BASE_URL}/api/control/prompts",
            json={"name": "refund_handler", "template": "Answer briefly: {{input}}", "variables": ["input"], "activate": True},
        )
        await client.post(
            f"{BASE_URL}/api/control/prompts",
            json={
                "name": "refund_handler",
                "template": "You are Tomato Support. Apply the 30-day policy and state eligible or not eligible: {{input}}",
                "variables": ["input"],
                "activate": False,
            },
        )
        await client.post(
            f"{BASE_URL}/api/control/prompts/datasets",
            json={
                "name": "refund-basics",
                "items": [
                    {"input": "Order delivered 5 days ago, can I get a refund?", "expected_output": "eligible"},
                    {"input": "Order delivered 45 days ago, can I get a refund?", "expected_output": "not eligible"},
                ],
            },
        )
        eval_resp = await client.post(
            f"{BASE_URL}/api/control/prompts/evals/run",
            json={
                "prompt_name": "refund_handler",
                "dataset_name": "refund-basics",
                "version_a": 1,
                "version_b": 2,
                "model_a": "openai/gpt-oss-20b",
                "model_b": "gemini-flash-latest",
                "api_key": api_key,
            },
        )
        print(f"   Eval status: {eval_resp.json()}")

        # 3. M8: Run Refund Agent through live gateway
        print("3. Running M8 Refund Agent...")
        os.environ["GATEWAY_PUBLIC_URL"] = BASE_URL
        from agent.main import run_refund_agent

        agent_reply = await run_refund_agent("I want a refund for order #12345", api_key)
        print(f"   Agent Reply: {agent_reply}")

        # 4. G2: 50 concurrent streams load test
        print("4. Running G2 50-concurrent-streams load test...")

        async def _one_stream(idx: int) -> tuple[float, float]:
            t0 = time.perf_counter()
            ttfc = 0.0
            oh = 0.0
            async with client.stream(
                "POST",
                f"{BASE_URL}/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={"model": "auto", "stream": True, "messages": [{"role": "user", "content": f"Hi #{idx}"}]},
            ) as resp:
                oh = float(resp.headers.get("X-Tomato-Overhead-Ms", 0.0))
                async for _ in resp.aiter_lines():
                    if ttfc == 0.0:
                        ttfc = (time.perf_counter() - t0) * 1000
                        break
            return ttfc, oh

        results = await asyncio.gather(*[_one_stream(i) for i in range(50)], return_exceptions=True)
        valid = [res for res in results if isinstance(res, tuple)]
        ohs = sorted(x[1] for x in valid)
        ttfcs = sorted(x[0] for x in valid)
        oh_p50 = statistics.median(ohs) if ohs else 0.0
        oh_p95 = ohs[int(len(ohs) * 0.95) - 1] if ohs else 0.0
        ttfc_p50 = statistics.median(ttfcs) if ttfcs else 0.0
        ttfc_p95 = ttfcs[int(len(ttfcs) * 0.95) - 1] if ttfcs else 0.0
        print(f"   Success: {len(valid)}/50 | Gateway Overhead p50={oh_p50:.1f}ms p95={oh_p95:.1f}ms | TTFC p50={ttfc_p50:.1f}ms p95={ttfc_p95:.1f}ms")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        BASE_URL = sys.argv[1].rstrip("/")
    asyncio.run(run_verification())
