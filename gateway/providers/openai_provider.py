from collections.abc import AsyncIterator
from typing import Any
import httpx

from gateway.config import settings
from gateway.providers.base import BaseProvider, ProviderError


class OpenAICompatibleProvider(BaseProvider):
    """Reusable adapter for OpenAI and OpenAI-compatible provider endpoints."""

    def __init__(
        self,
        name: str,
        base_url: str,
        api_key: str,
        default_models: list[str],
        timeout_seconds: float = 45.0,
    ):
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key.strip()
        self.default_models = default_models
        self.timeout = httpx.Timeout(timeout_seconds, connect=10.0)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    def _prepare_payload(self, payload: dict[str, Any], model: str, stream: bool) -> dict[str, Any]:
        body = {k: v for k, v in payload.items() if k not in {"prompt_name", "prompt_variables"} and v is not None}
        body["model"] = model
        body["stream"] = stream
        if stream:
            body.setdefault("stream_options", {"include_usage": True})
        return body

    async def chat_completion(self, payload: dict[str, Any], model: str) -> dict[str, Any]:
        if not self.api_key:
            raise ProviderError(self.name, 503, f"API key not configured for provider {self.name}")

        body = self._prepare_payload(payload, model, stream=False)
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                resp = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers=self._headers(),
                    json=body,
                )
            except httpx.TimeoutException as exc:
                raise ProviderError(self.name, 504, f"{self.name} timed out: {exc}") from exc
            except httpx.HTTPError as exc:
                raise ProviderError(self.name, 502, f"{self.name} network error: {exc}") from exc

        if resp.status_code >= 400:
            raise ProviderError(self.name, resp.status_code, resp.text)
        return resp.json()

    async def stream_chat_completion(
        self, payload: dict[str, Any], model: str
    ) -> AsyncIterator[bytes]:
        if not self.api_key:
            raise ProviderError(self.name, 503, f"API key not configured for provider {self.name}")

        body = self._prepare_payload(payload, model, stream=True)
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                async with client.stream(
                    "POST",
                    f"{self.base_url}/chat/completions",
                    headers=self._headers(),
                    json=body,
                ) as resp:
                    if resp.status_code >= 400:
                        err_bytes = await resp.aread()
                        raise ProviderError(self.name, resp.status_code, err_bytes.decode("utf-8", "ignore"))
                    async for line in resp.aiter_lines():
                        if line:
                            yield (line + "\n\n").encode("utf-8")
            except httpx.TimeoutException as exc:
                raise ProviderError(self.name, 504, f"{self.name} stream timed out: {exc}") from exc
            except httpx.HTTPError as exc:
                raise ProviderError(self.name, 502, f"{self.name} stream network error: {exc}") from exc


def create_openai_provider() -> OpenAICompatibleProvider:
    return OpenAICompatibleProvider(
        name="openai",
        base_url="https://api.openai.com/v1",
        api_key=settings.openai_api_key,
        default_models=["gpt-4o-mini", "gpt-4o"],
    )
