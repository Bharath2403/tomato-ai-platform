-- Enable required extensions
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS vector;

-- Teams
CREATE TABLE IF NOT EXISTS teams (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name VARCHAR(128) NOT NULL UNIQUE,
    routing_policy VARCHAR(32) NOT NULL DEFAULT 'cheapest',
    budget_inr NUMERIC(12, 4) NOT NULL DEFAULT 1000.0000,
    spent_inr NUMERIC(12, 4) NOT NULL DEFAULT 0.0000,
    token_budget BIGINT NOT NULL DEFAULT 10000000,
    tokens_used BIGINT NOT NULL DEFAULT 0,
    rpm_limit INT NOT NULL DEFAULT 60,
    blocked_topics TEXT[] NOT NULL DEFAULT '{}',
    ab_test_config JSONB DEFAULT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- API Keys
CREATE TABLE IF NOT EXISTS api_keys (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    key_hash VARCHAR(64) NOT NULL UNIQUE,
    key_prefix VARCHAR(16) NOT NULL,
    team_id UUID NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
    label VARCHAR(64) DEFAULT 'default',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_api_keys_hash ON api_keys(key_hash);

-- Prompt Registry
CREATE TABLE IF NOT EXISTS prompts (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    team_id UUID REFERENCES teams(id) ON DELETE CASCADE,
    name VARCHAR(128) NOT NULL,
    version INT NOT NULL,
    template TEXT NOT NULL,
    variables JSONB NOT NULL DEFAULT '[]'::jsonb,
    is_active BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (name, version)
);
CREATE INDEX IF NOT EXISTS idx_prompts_name_active ON prompts(name, is_active);

-- Traces (async populated by trace_worker)
CREATE TABLE IF NOT EXISTS traces (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    request_id VARCHAR(64) NOT NULL,
    team_id UUID REFERENCES teams(id) ON DELETE SET NULL,
    route VARCHAR(128) NOT NULL DEFAULT '/v1/chat/completions',
    routing_policy VARCHAR(32),
    provider VARCHAR(64),
    model VARCHAR(128),
    tokens_in INT NOT NULL DEFAULT 0,
    tokens_out INT NOT NULL DEFAULT 0,
    cost_inr NUMERIC(12, 6) NOT NULL DEFAULT 0,
    latency_ms INT NOT NULL DEFAULT 0,
    gateway_overhead_ms INT NOT NULL DEFAULT 0,
    cache_hit BOOLEAN NOT NULL DEFAULT FALSE,
    fallback_used BOOLEAN NOT NULL DEFAULT FALSE,
    pii_redacted BOOLEAN NOT NULL DEFAULT FALSE,
    ab_variant VARCHAR(16) DEFAULT NULL,
    status VARCHAR(32) NOT NULL DEFAULT 'success',
    error_message TEXT DEFAULT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_traces_team_created ON traces(team_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_traces_created ON traces(created_at DESC);

-- Eval Datasets
CREATE TABLE IF NOT EXISTS eval_datasets (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    team_id UUID REFERENCES teams(id) ON DELETE CASCADE,
    name VARCHAR(128) NOT NULL UNIQUE,
    items JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Eval Runs
CREATE TABLE IF NOT EXISTS eval_runs (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    team_id UUID REFERENCES teams(id) ON DELETE CASCADE,
    prompt_name VARCHAR(128) NOT NULL,
    dataset_name VARCHAR(128) NOT NULL,
    version_a INT NOT NULL,
    version_b INT NOT NULL,
    model_a VARCHAR(128) NOT NULL,
    model_b VARCHAR(128) NOT NULL,
    results JSONB NOT NULL DEFAULT '{}'::jsonb,
    status VARCHAR(32) NOT NULL DEFAULT 'pending',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Semantic Cache (pgvector, 1536 dims for text-embedding-3-small / padded fallback)
CREATE TABLE IF NOT EXISTS cache_entries (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    team_id UUID NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
    prompt_hash VARCHAR(64) NOT NULL,
    embedding vector(1536) NOT NULL,
    request_text TEXT NOT NULL,
    response_body JSONB NOT NULL,
    ttl_seconds INT NOT NULL DEFAULT 3600,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_cache_team_prompt ON cache_entries(team_id, prompt_hash, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_cache_embedding ON cache_entries USING hnsw (embedding vector_cosine_ops);

-- Shadow Traffic Results (Bonus)
CREATE TABLE IF NOT EXISTS shadow_traffic_results (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    request_id VARCHAR(64) NOT NULL,
    primary_provider VARCHAR(64) NOT NULL,
    shadow_provider VARCHAR(64) NOT NULL,
    primary_model VARCHAR(128) NOT NULL,
    shadow_model VARCHAR(128) NOT NULL,
    primary_response TEXT,
    shadow_response TEXT,
    quality_match BOOLEAN,
    latency_diff_ms INT,
    cost_diff_inr NUMERIC(12, 6),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
