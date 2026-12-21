import asyncio
import json
import os
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
import redis.asyncio as aioredis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from control_plane.database import (
    AsyncSessionLocal,
    ensure_schema_initialized,
    get_db,
    get_redis,
    redis_pool,
)
from control_plane.routes import eval_hooks, prompts, teams
from dashboard import api as dashboard_api
from gateway.cache.semantic_cache import is_cacheable, lookup_semantic_cache, store_semantic_cache
from gateway.config import compute_cost_inr, settings
from gateway.middleware.auth import authenticate_api_key
from gateway.middleware.budget import check_budget, record_usage, seed_budgets_from_db
from gateway.middleware.pii_redactor import redact_messages
from gateway.middleware.rate_limiter import check_rate_limit
from gateway.middleware.schema_validator import (
    build_repair_messages,
    extract_json_schema,
    validate_json_output,
)
from gateway.middleware.topic_filter import check_blocked_topics
from gateway.models import ChatCompletionRequest
from gateway.providers.base import ProviderError
from gateway.providers.registry import get_provider
from gateway.routing.circuit_breaker import CircuitBreaker
from gateway.routing.fallback import (
    execute_with_fallback,
    parse_chaos_provider,
    stream_with_fallback,
)
from gateway.routing.router import resolve_route_candidates
from gateway.tracing.emitter import emit_trace
from trace_worker.store import insert_traces_batch

IS_VERCEL = os.getenv("VERCEL") == "1"


async def _persist_trace(redis_client: aioredis.Redis, trace_data: dict[str, Any]) -> None:
    try:
        await emit_trace(redis_client, trace_data)
    except Exception:
        pass
    if IS_VERCEL:
        try:
            await insert_traces_batch([trace_data])
        except Exception:
            pass

@asynccontextmanager
async def lifespan(_app: FastAPI):
    worker_task = None
    try:
        await ensure_schema_initialized()
        await seed_budgets_from_db(redis_pool)
        if os.getenv("RUN_EMBEDDED_WORKER", "false").lower() == "true" and os.getenv("REDIS_URL"):
            from trace_worker.main import run_worker
            worker_task = asyncio.create_task(run_worker())
    except Exception:
        pass
    yield
    if worker_task:
        worker_task.cancel()


app = FastAPI(title="Tomato AI Platform Gateway", version="1.0.0", lifespan=lifespan)

app.include_router(eval_hooks.router)
app.include_router(teams.router)
app.include_router(prompts.router)
app.include_router(dashboard_api.router)

DASHBOARD_DIR = Path(__file__).resolve().parent.parent / "dashboard"
if DASHBOARD_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(DASHBOARD_DIR)), name="static")


@app.get("/")
@app.get("/api/index.py")
async def serve_dashboard():
    index_path = DASHBOARD_DIR / "index.html"
    if index_path.exists():
        return FileResponse(str(index_path))
    return {"service": "Tomato AI Platform Gateway", "status": "ok"}


@app.get("/health")
async def health():
    db_status = "ok"
    try:
        await ensure_schema_initialized()
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT 1"))
    except Exception as exc:
        db_status = f"error: {type(exc).__name__}: {exc}"
    return {"status": "healthy" if db_status == "ok" else "degraded", "db": db_status}


async def _resolve_prompt_if_needed(
    req: ChatCompletionRequest, messages: list[dict[str, Any]], db: AsyncSession
) -> list[dict[str, Any]]:
    if not req.prompt_name:
        return messages
    row = (
        await db.execute(
            text("SELECT template FROM prompts WHERE name = :n AND is_active = TRUE LIMIT 1"),
            {"n": req.prompt_name},
        )
    ).mappings().first()
    if not row:
        return messages
    rendered = row["template"]
    for k, v in (req.prompt_variables or {}).items():
        rendered = rendered.replace(f"{{{{{k}}}}}", str(v))
    return [{"role": "system", "content": rendered}, *messages]


async def _run_shadow_traffic(
    request_id: str,
    primary_provider: str,
    primary_model: str,
    primary_content: str,
    primary_latency_ms: int,
    primary_cost_inr: float,
    payload: dict[str, Any],
) -> None:
    shadow_prov_name = settings.shadow_provider
    shadow_model = settings.shadow_model
    provider = get_provider(shadow_prov_name)
    if not provider:
        return
    t0 = time.perf_counter()
    try:
        resp = await provider.chat_completion(payload, shadow_model)
        shadow_latency = int((time.perf_counter() - t0) * 1000)
        shadow_content = resp["choices"][0]["message"].get("content") or ""
        usage = resp.get("usage", {})
        shadow_cost = compute_cost_inr(
            shadow_prov_name,
            shadow_model,
            int(usage.get("prompt_tokens", 0)),
            int(usage.get("completion_tokens", 0)),
        )
        from difflib import SequenceMatcher
        quality_match = SequenceMatcher(
            None, primary_content.strip().lower(), shadow_content.strip().lower()
        ).ratio() >= 0.75
        async with AsyncSessionLocal() as db:
            await db.execute(
                text("""
                    INSERT INTO shadow_traffic_results (
                        request_id, primary_provider, shadow_provider,
                        primary_model, shadow_model, primary_response, shadow_response,
                        quality_match, latency_diff_ms, cost_diff_inr
                    ) VALUES (
                        :rid, :pp, :sp, :pm, :sm, :pr, :sr, :qm, :ld, :cd
                    )
                """),
                {
                    "rid": request_id,
                    "pp": primary_provider,
                    "sp": shadow_prov_name,
                    "pm": primary_model,
                    "sm": shadow_model,
                    "pr": primary_content[:1000],
                    "sr": shadow_content[:1000],
                    "qm": quality_match,
                    "ld": shadow_latency - primary_latency_ms,
                    "cd": round(shadow_cost - primary_cost_inr, 6),
                },
            )
            await db.commit()
    except Exception:
        pass


def _cache_hit_sse_stream(cached_resp: dict[str, Any]):
    content = ""
    choices = cached_resp.get("choices", [])
    if choices:
        content = choices[0].get("message", {}).get("content") or ""
    chunk = {
        "id": cached_resp.get("id", f"chatcmpl-{uuid.uuid4().hex[:12]}"),
        "object": "chat.completion.chunk",
        "model": cached_resp.get("model", "cached"),
        "choices": [{"index": 0, "delta": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
    }

    async def _gen():
        yield f"data: {json.dumps(chunk)}\n\n".encode("utf-8")
        yield b"data: [DONE]\n\n"

    return _gen()


@app.post("/v1/chat/completions")
async def chat_completions(
    req: ChatCompletionRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    authorization: str | None = Header(default=None),
    x_tomato_chaos: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
    redis_client: aioredis.Redis = Depends(get_redis),
):
    req_start = time.perf_counter()
    request_id = f"req_{uuid.uuid4().hex[:16]}"

    # [1] Auth
    team = await authenticate_api_key(authorization, redis_client, db)
    team_id = team["team_id"]

    # [2] Rate limit (RPM)
    key_id = authorization.split(" ", 1)[1].strip()[:16]
    await check_rate_limit(redis_client, f"{team_id}:{key_id}", int(team["rpm_limit"]))

    # [3] Budget check
    await check_budget(team, redis_client)

    # [4] Prompt resolution + PII Redaction
    raw_messages = [m.model_dump(exclude_none=True) for m in req.messages]
    resolved_messages = await _resolve_prompt_if_needed(req, raw_messages, db)
    sanitized_messages, pii_redacted = redact_messages(resolved_messages)

    # [5] Topic filter
    check_blocked_topics(sanitized_messages, team.get("blocked_topics"))

    payload = req.model_dump(exclude_none=True)
    payload["messages"] = sanitized_messages

    # [6] Semantic cache lookup
    cache_eligible = is_cacheable(payload, pii_redacted)
    if cache_eligible:
        cached = await lookup_semantic_cache(
            team_id, sanitized_messages, req.model, redis_client, db
        )
        if cached:
            latency_ms = int((time.perf_counter() - req_start) * 1000)
            background_tasks.add_task(
                _persist_trace,
                redis_client,
                {
                    "request_id": request_id,
                    "team_id": team_id,
                    "routing_policy": team["routing_policy"],
                    "provider": "semantic_cache",
                    "model": cached.get("model", req.model),
                    "tokens_in": 0,
                    "tokens_out": 0,
                    "cost_inr": 0.0,
                    "latency_ms": latency_ms,
                    "gateway_overhead_ms": latency_ms,
                    "cache_hit": True,
                    "fallback_used": False,
                    "pii_redacted": pii_redacted,
                    "status": "success",
                },
            )
            if req.stream:
                return StreamingResponse(
                    _cache_hit_sse_stream(cached),
                    media_type="text/event-stream",
                    headers={"X-Tomato-Overhead-Ms": str(latency_ms)},
                )
            return JSONResponse(content=cached, headers={"X-Tomato-Overhead-Ms": str(latency_ms)})

    # [7] Routing & Chaos setup
    candidates, ab_variant = resolve_route_candidates(
        req.model, team["routing_policy"], team.get("ab_test_config")
    )
    chaos_fail_provider = parse_chaos_provider(x_tomato_chaos)
    cb = CircuitBreaker(redis_client)

    json_schema = extract_json_schema(req.response_format)

    # [8] Streaming path (skip buffered streaming if JSON schema repair is requested)
    if req.stream and json_schema is None:
        try:
            overhead_ms = int((time.perf_counter() - req_start) * 1000)
            stream_iter, used_provider, used_model, fallback_used = await stream_with_fallback(
                candidates, payload, cb, chaos_fail_provider
            )
        except ProviderError as exc:
            await emit_trace(
                redis_client,
                {
                    "request_id": request_id,
                    "team_id": team_id,
                    "routing_policy": team["routing_policy"],
                    "provider": exc.provider,
                    "model": req.model,
                    "latency_ms": int((time.perf_counter() - req_start) * 1000),
                    "pii_redacted": pii_redacted,
                    "status": "error",
                    "error_message": exc.message[:300],
                },
            )
            raise HTTPException(status_code=503, detail=f"All providers failed: {exc.message}")

        async def _instrumented_stream():
            tokens_in = 0
            tokens_out = 0
            try:
                async for chunk in stream_iter:
                    text_chunk = chunk.decode("utf-8", "ignore")
                    for line in text_chunk.splitlines():
                        if line.startswith("data: ") and line != "data: [DONE]":
                            try:
                                parsed = json.loads(line[6:])
                                usage = parsed.get("usage")
                                if usage:
                                    tokens_in = int(usage.get("prompt_tokens", tokens_in))
                                    tokens_out = int(usage.get("completion_tokens", tokens_out))
                            except Exception:
                                pass
                    yield chunk
            finally:
                total_ms = int((time.perf_counter() - req_start) * 1000)
                cost = compute_cost_inr(used_provider, used_model, tokens_in, tokens_out)
                asyncio.create_task(record_usage(team_id, tokens_in, tokens_out, cost, redis_client))
                asyncio.create_task(
                    emit_trace(
                        redis_client,
                        {
                            "request_id": request_id,
                            "team_id": team_id,
                            "routing_policy": team["routing_policy"],
                            "provider": used_provider,
                            "model": used_model,
                            "tokens_in": tokens_in,
                            "tokens_out": tokens_out,
                            "cost_inr": cost,
                            "latency_ms": total_ms,
                            "gateway_overhead_ms": overhead_ms,
                            "cache_hit": False,
                            "fallback_used": fallback_used,
                            "pii_redacted": pii_redacted,
                            "ab_variant": ab_variant,
                            "status": "success",
                        },
                    )
                )

        return StreamingResponse(
            _instrumented_stream(),
            media_type="text/event-stream",
            headers={"X-Tomato-Overhead-Ms": str(overhead_ms)},
        )

    # [9] Non-streaming path (or buffered JSON-schema path)
    pre_provider_ms = int((time.perf_counter() - req_start) * 1000)
    try:
        resp_data, used_provider, used_model, fallback_used = await execute_with_fallback(
            candidates, payload, cb, chaos_fail_provider
        )
    except ProviderError as exc:
        await emit_trace(
            redis_client,
            {
                "request_id": request_id,
                "team_id": team_id,
                "routing_policy": team["routing_policy"],
                "provider": exc.provider,
                "model": req.model,
                "latency_ms": int((time.perf_counter() - req_start) * 1000),
                "pii_redacted": pii_redacted,
                "status": "error",
                "error_message": exc.message[:300],
            },
        )
        raise HTTPException(status_code=503, detail=f"All providers failed: {exc.message}")

    # Schema validation + 1 automatic repair retry
    if json_schema is not None:
        content = resp_data["choices"][0]["message"].get("content") or ""
        valid, err_msg = validate_json_output(content, json_schema)
        if not valid and err_msg:
            repair_payload = {
                **payload,
                "messages": build_repair_messages(sanitized_messages, content, err_msg),
            }
            resp_data, used_provider, used_model, _ = await execute_with_fallback(
                [(used_provider, used_model), *candidates],
                repair_payload,
                cb,
                chaos_fail_provider,
            )

    usage = resp_data.get("usage", {})
    tokens_in = int(usage.get("prompt_tokens", 0))
    tokens_out = int(usage.get("completion_tokens", 0))
    cost_inr = compute_cost_inr(used_provider, used_model, tokens_in, tokens_out)
    total_ms = int((time.perf_counter() - req_start) * 1000)

    # [10] Post-processing: await on Vercel serverless so lambda doesn't freeze before DB writes
    trace_payload = {
        "request_id": request_id,
        "team_id": team_id,
        "routing_policy": team["routing_policy"],
        "provider": used_provider,
        "model": used_model,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "cost_inr": cost_inr,
        "latency_ms": total_ms,
        "gateway_overhead_ms": pre_provider_ms,
        "cache_hit": False,
        "fallback_used": fallback_used,
        "pii_redacted": pii_redacted,
        "ab_variant": ab_variant,
        "status": "success",
    }
    if IS_VERCEL:
        tasks = [
            record_usage(team_id, tokens_in, tokens_out, cost_inr, redis_client),
            _persist_trace(redis_client, trace_payload),
        ]
        if cache_eligible:
            tasks.append(store_semantic_cache(team_id, sanitized_messages, req.model, resp_data))
        await asyncio.gather(*tasks, return_exceptions=True)
    else:
        background_tasks.add_task(record_usage, team_id, tokens_in, tokens_out, cost_inr, redis_client)
        if cache_eligible:
            background_tasks.add_task(
                store_semantic_cache, team_id, sanitized_messages, req.model, resp_data
            )
        background_tasks.add_task(_persist_trace, redis_client, trace_payload)
    if settings.enable_shadow_traffic:
        content_txt = resp_data["choices"][0]["message"].get("content") or ""
        asyncio.create_task(
            _run_shadow_traffic(
                request_id, used_provider, used_model, content_txt, total_ms, cost_inr, payload
            )
        )

    if req.stream:
        return StreamingResponse(
            _cache_hit_sse_stream(resp_data),
            media_type="text/event-stream",
            headers={"X-Tomato-Overhead-Ms": str(pre_provider_ms)},
        )
    return JSONResponse(content=resp_data, headers={"X-Tomato-Overhead-Ms": str(pre_provider_ms)})
