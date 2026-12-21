from gateway.providers.base import BaseProvider
from gateway.providers.gemini_provider import create_gemini_provider
from gateway.providers.groq_provider import create_groq_provider

PROVIDERS: dict[str, BaseProvider] = {
    "groq": create_groq_provider(),
    "gemini": create_gemini_provider(),
}

MODEL_TO_PROVIDER: dict[str, str] = {
    "llama-3.1-8b-instant": "groq",
    "llama-3.3-70b-versatile": "groq",
    "gemini-2.5-flash": "gemini",
    "gemini-2.5-pro": "gemini",
}


def get_provider(name: str) -> BaseProvider | None:
    return PROVIDERS.get(name)


def list_provider_names() -> list[str]:
    return list(PROVIDERS.keys())
