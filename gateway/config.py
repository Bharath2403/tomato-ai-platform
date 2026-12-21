from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://tomato:tomato_secret@localhost:5432/tomato_ai"
    redis_url: str = "redis://localhost:6379/0"

    groq_api_key: str = ""
    gemini_api_key: str = ""
    openai_api_key: str = ""  # Optional; embeddings fall back to local deterministic vectors if unset

    gateway_host: str = "0.0.0.0"
    gateway_port: int = 8000
    gateway_public_url: str = "http://localhost:8000"
    enable_eval_hooks: bool = True

    semantic_cache_threshold: float = 0.93
    semantic_cache_ttl_seconds: int = 3600

    circuit_breaker_threshold: int = 5
    circuit_breaker_window_seconds: int = 60
    circuit_breaker_cooldown_seconds: int = 30

    enable_shadow_traffic: bool = False
    shadow_provider: str = "gemini"
    shadow_model: str = "gemini-flash-latest"


settings = Settings()
settings.groq_api_key = settings.groq_api_key.strip()
settings.gemini_api_key = settings.gemini_api_key.strip()
settings.openai_api_key = settings.openai_api_key.strip()

# Cost per 1K tokens in INR (approximate)
COST_PER_1K_TOKENS_INR: dict[str, dict[str, dict[str, float]]] = {
    "groq": {
        "openai/gpt-oss-20b": {"input": 0.004, "output": 0.007},
        "openai/gpt-oss-120b": {"input": 0.015, "output": 0.045},
        "qwen/qwen3.8-27b": {"input": 0.010, "output": 0.030},
    },
    "gemini": {
        "gemini-flash-latest": {"input": 0.006, "output": 0.025},
        "gemini-3.8-flash": {"input": 0.006, "output": 0.025},
        "gemini-3.6-flash": {"input": 0.005, "output": 0.020},
    },
}


def compute_cost_inr(provider: str, model: str, tokens_in: int, tokens_out: int) -> float:
    rates = COST_PER_1K_TOKENS_INR.get(provider, {}).get(model, {"input": 0.02, "output": 0.06})
    return round((tokens_in / 1000.0) * rates["input"] + (tokens_out / 1000.0) * rates["output"], 6)
