from gateway.config import settings
from gateway.providers.openai_provider import OpenAICompatibleProvider


def create_gemini_provider() -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider(
        name="gemini",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        api_key=settings.gemini_api_key,
        default_models=["gemini-2.5-flash", "gemini-2.5-pro"],
    )
