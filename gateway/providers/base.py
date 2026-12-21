from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from typing import Any


class ProviderError(Exception):
    def __init__(self, provider: str, status_code: int, message: str):
        super().__init__(message)
        self.provider = provider
        self.status_code = status_code
        self.message = message


class BaseProvider(ABC):
    name: str
    default_models: list[str]

    @abstractmethod
    async def chat_completion(self, payload: dict[str, Any], model: str) -> dict[str, Any]:
        """Execute a non-streaming chat completion and return OpenAI-compatible JSON."""

    @abstractmethod
    async def stream_chat_completion(
        self, payload: dict[str, Any], model: str
    ) -> AsyncIterator[bytes]:
        """Yield raw SSE lines (`data: ...\n\n`) in OpenAI-compatible format."""
