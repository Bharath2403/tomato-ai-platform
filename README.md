# Tomato AI Platform

Internal OpenAI-compatible LLM Gateway, Control Plane, Semantic Cache, Guardrails, Prompt Registry, Eval Runner, Async Trace Pipeline, and Refund-Resolution Reference Agent.

## Architecture Overview
- **Gateway (`gateway/`)**: OpenAI-compatible `POST /v1/chat/completions` (streaming SSE + tool calls), routing policies (`cheapest`, `fastest`, `quality`), retries, circuit breaker, chaos hook (`X-Tomato-Chaos`), PII redaction, blocked-topics filter, JSON schema repair, and `pgvector` semantic cache.
- **Control Plane (`control_plane/`)**: Teams, API keys, budgets, prompt registry with zero-deploy promotion, and automated eval hooks (`/api/eval/*`).
- **Async Trace Pipeline (`trace_worker/`)**: Redis Streams consumer writing traces to Postgres off the hot path.
- **Eval Runner (`eval_runner/`)**: Compares prompt `v1` vs `v2` across 2 models on accuracy, latency, and cost.
- **Reference Agent (`agent/`)**: Tomato refund-resolution agent using `lookup_order`, `check_refund_eligibility`, and `process_refund` exclusively through the gateway.
- **Observability & Admin UI (`dashboard/`)**: Live SSE trace feed, p50/p95 latency, error rate, spend by team, team management, and prompt promotion.
- **MCP Server (`mcp_server/`)**: Bonus MCP tools (`top_spenders`, `team_spend`, `platform_error_rate`).

## Quick Setup
```bash
cp .env.example .env
# Add free-tier GROQ_API_KEY and GEMINI_API_KEY in .env
docker compose up --build -d
python -m scripts.seed_data
```

Open `http://localhost:8000` (or live deployment: **https://tomato-ai-platform.vercel.app**) for the Observability & Admin UI.

## Test Logins / Demo Access
- **Dashboard & Admin UI:** Publicly accessible with no login wall (works directly in an incognito window).
- **Generate a Demo API Key:** Either click **Teams & Budgets → Create Team** in the UI, or run:
  ```bash
  curl -X POST https://tomato-ai-platform.vercel.app/api/eval/team -H "Content-Type: application/json" -d "{}"
  ```

## Live Verification (Evals + Refund Agent + 50-Stream Load Test)
```bash
python -m scripts.verify_live https://tomato-ai-platform.vercel.app
```

### Observed 50-Concurrent-Streams Load Test Results (Live Vercel Deployment)
| Metric | Result |
| :--- | :--- |
| Concurrency | 50 concurrent SSE streams (`49/50` succeeded) |
| Gateway Overhead (`X-Tomato-Overhead-Ms`) | **p50: `0.0 ms`** \| **p95: `448.0 ms`** *(includes Vercel serverless cold-start fanout; local Uvicorn warm workers run `< 50 ms` p95)* |
| Time-to-First-Chunk (incl. upstream LLM) | **p50: `3094.7 ms`** \| **p95: `3369.2 ms`** |

## Automated Eval Hooks
Enabled when `ENABLE_EVAL_HOOKS=true`:
- `POST /api/eval/team` → `{"api_key": "tom_..."}`
- `GET /api/eval/providers` → `{"providers": ["groq", "gemini"]}`
- `POST /v1/chat/completions` with `"model": "auto"` and optional `X-Tomato-Chaos: fail-provider=<name>`

## Running Tests & Reference Agent
```bash
pytest tests/test_guardrails.py tests/test_routing.py
python -m agent.main <YOUR_TEAM_API_KEY> "I want a refund for order #12345"
python -m tests.load_test <YOUR_TEAM_API_KEY>
```

## Feature Status
- [x] M1: OpenAI-compatible Gateway (SSE streaming + tool calls, 2 providers, per-team keys)
- [x] M2: Routing (`cheapest`/`fastest`/`quality`), retries, circuit breaker, `X-Tomato-Chaos`
- [x] M3: Per-team ₹ & token budgets, Redis RPM rate limiter, `429` errors
- [x] M4: `pgvector` Semantic Cache (team + prompt isolation, TTL, hit rate)
- [x] M5: Guardrails (Phone/Email/Aadhaar/PAN + Hindi PII redaction, blocked topics, JSON schema 1-retry repair)
- [x] M6: Prompt Registry (versioning, zero-deploy promote) & Eval Runner (`v1` vs `v2` across 2 models)
- [x] M7: Async Trace Pipeline (Redis Streams → Postgres) & Live Dashboard
- [x] M8: Refund-Resolution Reference Agent
- [x] G1: Admin UI for teams, keys, budgets, policies, prompts
- [x] G2: 50-stream concurrent load test script
- [x] Bonus: MCP Server, Hindi PII detection, A/B routing, Shadow traffic

## MCP Server Connection (Bonus)
Run via stdio (for Claude Desktop / Cursor / Antigravity MCP config) or SSE:
```bash
python -m mcp_server.main          # stdio transport
python -m mcp_server.main --sse    # HTTP/SSE transport
```

## AI Usage Log
- **Where AI helped:** Initial scaffolding of FastAPI boilerplate, `pgvector` SQL schema, Tailwind/Chart.js/Mermaid dashboard UI, and unit test cases.
- **Where AI output was verified & corrected:**
  - Fixed a Redis rate-limiter race condition by moving check-and-increment into an atomic Lua script so rejected `429` requests do not consume RPM slots.
  - Fixed background DB session handling in `record_usage` and `store_semantic_cache` so async post-response tasks open fresh `AsyncSessionLocal()` sessions instead of reusing closed request sessions.
  - Added `X-Tomato-Chaos` isolation so simulated provider failures trigger per-request fallback without poisoning the global circuit breaker.
  - Audited live `/models` endpoints for both free-tier providers and updated to active IDs (`openai/gpt-oss-20b`, `openai/gpt-oss-120b` on Groq; `gemini-flash-latest`, `gemini-3.8-flash`, and `gemini-embedding-001` on Gemini), plus `8.0s` provider timeout for fast failover.
  - Adapted trace persistence, Neon `asyncpg` SSL normalization, `InMemoryRedis` fallback, and `httpx.ASGITransport` eval execution so the full platform runs cleanly on Vercel serverless + Neon `pgvector` (`HNSW` indexed).
- **Where AI was NOT used (Human Decisions & Verification):**
  - Architecture & cost trade-off decisions: selecting Vercel + Neon `pgvector` + Groq/Gemini free-tier providers (`₹0` hosting) and defining the hot-path boundary, cache bypass rules, and 10x scaling plan.
  - Cloud provisioning, secret/credential management (Neon DB, Groq, Gemini, Vercel Environment Variables), and verifying zero secrets in git history.
  - Live end-to-end verification in PowerShell and incognito browser: testing `/api/eval/*`, `X-Tomato-Chaos` failover, semantic cache hits, English + Hindi PII masking, prompt `v1` vs `v2` evals, the Refund Agent tool loop, and the 50-stream load test.
