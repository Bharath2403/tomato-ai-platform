from gateway.providers.base import BaseProvider
from gateway.providers.gemini_provider import create_gemini_provider
from gateway.providers.groq_provider import create_groq_provider

PROVIDERS: dict[str, BaseProvider] = {
    "groq": create_groq_provider(),
    "gemini": create_gemini_provider(),
}

MODEL_TO_PROVIDER: dict[str, str] = {
    "openai/gpt-oss-20b": "groq",
    "openai/gpt-oss-120b": "groq",
    "qwen/qwen3.8-27b": "groq",
    "gemini-flash-latest": "gemini",
    "gemini-3.8-flash": "gemini",
    "gemini-3.6-flash": "gemini",
}


def get_provider(name: str) -> BaseProvider | None:
    return PROVIDERS.get(name)


def list_provider_names() -> list[str]:
    return list(PROVIDERS.keys())
