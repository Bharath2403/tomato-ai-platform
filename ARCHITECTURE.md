# Architecture — Tomato AI Platform

## System Diagram

```mermaid
flowchart LR
    Client["Product Teams / Refund Agent"] -->|POST /v1/chat/completions| GW["Gateway (FastAPI)"]
    GW -->|Auth, RPM, Budget, CB| Redis["Redis (Limits + CB + Streams)"]
    GW -->|Semantic Cache| PG["Postgres + pgvector"]
    GW -->|Primary / Fallback| Groq["Groq API"]
    GW -->|Primary / Fallback| Gemini["Gemini API"]
    Redis -->|XREADGROUP| TW["Trace Worker"]
    TW -->|Batch Insert| PG
    UI["Dashboard & Admin UI"] -->|/api/dashboard & /api/control| GW
    ER["Eval Runner"] -->|v1 vs v2| GW
    MCP["MCP Server"] -->|Read Metrics| PG
```

## Data Model (PostgreSQL + pgvector)
- `teams`: `id`, `name`, `routing_policy` (`cheapest`/`fastest`/`quality`), `budget_inr`, `spent_inr`, `token_budget`, `tokens_used`, `rpm_limit`, `blocked_topics` (`text[]`), `ab_test_config` (`jsonb`)
- `api_keys`: `id`, `key_hash` (SHA-256), `key_prefix`, `team_id` (FK), `is_active`
- `prompts`: `id`, `name`, `version`, `template`, `variables` (`jsonb`), `is_active`
- `traces`: `id`, `request_id`, `team_id`, `provider`, `model`, `tokens_in`, `tokens_out`, `cost_inr`, `latency_ms`, `gateway_overhead_ms`, `cache_hit`, `fallback_used`, `pii_redacted`, `ab_variant`, `status`
- `cache_entries`: `id`, `team_id`, `prompt_hash`, `embedding` (`vector(1536)` with HNSW index), `response_body`, `ttl_seconds`
- `eval_datasets` & `eval_runs`: `items` (`jsonb`), `version_a`, `version_b`, `model_a`, `model_b`, `results` (`jsonb`)
- `shadow_traffic_results`: `request_id`, `primary_provider`, `shadow_provider`, `quality_match`, `latency_diff_ms`, `cost_diff_inr`

## Hot Path vs. Async Path
1. **Hot Path (ends when SSE stream closes / response returns):**
   Auth lookup (Redis) → RPM sliding window (Redis) → Budget check (Redis) → PII redaction → Blocked-topics check → Semantic cache lookup (`pgvector`) → Provider selection & fallback → Stream/JSON response.
2. **Async Path (never blocks request):**
   `XADD` trace to Redis Stream `tomato:traces` → `trace_worker` batch-inserts into Postgres `traces` → background budget DB sync → optional semantic cache insert → optional shadow traffic comparison.

## Circuit Breaker Design
- States: `CLOSED` → `OPEN` → `HALF_OPEN` → `CLOSED` stored in Redis (`cb:{provider}:state`).
- Opens after `CIRCUIT_BREAKER_THRESHOLD` (default 5) failures within 60s.
- Cooldown of 30s transitions `OPEN` → `HALF_OPEN` for a single probe request.
- `X-Tomato-Chaos: fail-provider=<name>` simulates failure **for that request only** without poisoning the global circuit breaker.

## Preventing Wrong Answers from Semantic Cache
- Strictly partitioned by `team_id` + `prompt_hash` (model + system prompt).
- High cosine similarity threshold (`0.93`) + TTL expiration.
- Cache is **bypassed** whenever `tools` are present, `temperature > 0.3`, `response_format` is set, or `pii_redacted == True`. (Requests omitting `temperature` are cached by default so standard FAQ/eval queries benefit from cache hits; callers needing creative variance can pass `temperature > 0.3`.)

## What Breaks First at 10x Traffic & Mitigations
1. **Postgres `traces` write throughput & `pgvector` index scans:** Partition `traces` by day (or swap `trace_worker/store.py` to ClickHouse) and add an HNSW index on `cache_entries(embedding)`.
2. **Single-node Redis:** Move to Redis Cluster / separate Redis instances for rate-limiting vs. Streams.
3. **Gateway worker concurrency:** Scale stateless `gateway` containers horizontally behind a load balancer.
