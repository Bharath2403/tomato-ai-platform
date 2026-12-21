from gateway.config import settings
from gateway.providers.openai_provider import OpenAICompatibleProvider


def create_groq_provider() -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider(
        name="groq",
        base_url="https://api.groq.com/openai/v1",
        api_key=settings.groq_api_key,
        default_models=["llama-3.1-8b-instant", "llama-3.3-70b-versatile"],
    )
