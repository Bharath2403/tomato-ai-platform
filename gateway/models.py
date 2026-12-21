from typing import Any, Literal
from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant", "tool"]
    content: str | list[Any] | None = None
    name: str | None = None
    tool_calls: list[dict[str, Any]] | None = None
    tool_call_id: str | None = None


class ChatCompletionRequest(BaseModel):
    model: str = "auto"
    messages: list[ChatMessage]
    temperature: float | None = None
    max_tokens: int | None = None
    stream: bool = False
    tools: list[dict[str, Any]] | None = None
    tool_choice: str | dict[str, Any] | None = None
    response_format: dict[str, Any] | None = None
    # Optional Tomato platform extensions
    prompt_name: str | None = None
    prompt_variables: dict[str, str] | None = None

    model_config = {"extra": "allow"}


class EvalTeamRequest(BaseModel):
    name: str | None = None
    rpm: int = Field(default=60, ge=1)
    budget_inr: float = Field(default=100.0, ge=0.0)
    token_budget: int = Field(default=10_000_000, ge=1)
    blocked_topics: list[str] = Field(default_factory=list)
    routing_policy: str = "cheapest"
