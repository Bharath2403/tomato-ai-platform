import json
import os
import time
import httpx
from sqlalchemy import text

from control_plane.database import AsyncSessionLocal
from eval_runner.scorer import score_response
from gateway.config import compute_cost_inr, settings
from gateway.providers.registry import MODEL_TO_PROVIDER


def render_template(template: str, variables: dict[str, str]) -> str:
    rendered = template
    for k, v in variables.items():
        rendered = rendered.replace(f"{{{{{k}}}}}", str(v))
    return rendered


async def execute_eval_run(run_id: str, api_key: str) -> None:
    async with AsyncSessionLocal() as db:
        run = (
            await db.execute(
                text("SELECT * FROM eval_runs WHERE id = CAST(:id AS UUID)"),
                {"id": run_id},
            )
        ).mappings().first()
        if not run:
            return

        ds = (
            await db.execute(
                text("SELECT items FROM eval_datasets WHERE name = :name"),
                {"name": run["dataset_name"]},
            )
        ).mappings().first()
        items = ds["items"] if ds else []

        prompts = {}
        for ver in (run["version_a"], run["version_b"]):
            p = (
                await db.execute(
                    text("SELECT template FROM prompts WHERE name = :n AND version = :v"),
                    {"n": run["prompt_name"], "v": ver},
                )
            ).mappings().first()
            prompts[ver] = p["template"] if p else "{{input}}"

    results: dict[str, dict] = {}
    combos = [
        (run["version_a"], run["model_a"]),
        (run["version_a"], run["model_b"]),
        (run["version_b"], run["model_a"]),
        (run["version_b"], run["model_b"]),
    ]

    from gateway.main import app as gateway_app

    use_asgi = os.getenv("VERCEL") == "1"
    client_kwargs: dict = {"timeout": 45.0}
    if use_asgi:
        client_kwargs["transport"] = httpx.ASGITransport(app=gateway_app)
        gateway_url = "http://gateway.local/v1/chat/completions"
    else:
        gateway_url = f"http://127.0.0.1:{settings.gateway_port}/v1/chat/completions"

    async with httpx.AsyncClient(**client_kwargs) as client:
        for ver, model in combos:
            key = f"v{ver}_{model}"
            scores, latencies, costs = [], [], []
            template = prompts[ver]

            for item in items:
                vars_dict = item.get("variables") or {"input": item.get("input", "")}
                prompt_text = render_template(template, vars_dict)
                expected = str(item.get("expected_output", ""))

                t0 = time.perf_counter()
                try:
                    resp = await client.post(
                        gateway_url,
                        headers={"Authorization": f"Bearer {api_key}"},
                        json={
                            "model": model,
                            "messages": [{"role": "user", "content": prompt_text}],
                            "temperature": 0.0,
                        },
                    )
                    latency_ms = int((time.perf_counter() - t0) * 1000)
                    if resp.status_code == 200:
                        data = resp.json()
                        content = data["choices"][0]["message"].get("content") or ""
                        usage = data.get("usage", {})
                        provider = MODEL_TO_PROVIDER.get(model, "openai")
                        cost = compute_cost_inr(
                            provider,
                            model,
                            int(usage.get("prompt_tokens", 0)),
                            int(usage.get("completion_tokens", 0)),
                        )
                        scores.append(score_response(content, expected))
                        latencies.append(latency_ms)
                        costs.append(cost)
                    else:
                        scores.append(0.0)
                        latencies.append(latency_ms)
                        costs.append(0.0)
                except Exception:
                    scores.append(0.0)
                    latencies.append(0)
                    costs.append(0.0)

            n = max(len(items), 1)
            results[key] = {
                "version": ver,
                "model": model,
                "accuracy": round(sum(scores) / n, 3),
                "avg_latency_ms": int(sum(latencies) / n),
                "avg_cost_inr": round(sum(costs) / n, 5),
                "samples": len(items),
            }

    async with AsyncSessionLocal() as db:
        await db.execute(
            text("""
                UPDATE eval_runs
                SET results = CAST(:results AS jsonb), status = 'completed'
                WHERE id = CAST(:id AS UUID)
            """),
            {"results": json.dumps(results), "id": run_id},
        )
        await db.commit()
