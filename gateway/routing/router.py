import random
from typing import Any
from gateway.providers.registry import MODEL_TO_PROVIDER

ROUTING_POLICIES: dict[str, list[tuple[str, str]]] = {
    "cheapest": [
        ("groq", "openai/gpt-oss-20b"),
        ("gemini", "gemini-flash-latest"),
        ("groq", "openai/gpt-oss-120b"),
        ("gemini", "gemini-3.8-flash"),
    ],
    "fastest": [
        ("groq", "openai/gpt-oss-20b"),
        ("gemini", "gemini-flash-latest"),
        ("groq", "openai/gpt-oss-120b"),
        ("gemini", "gemini-3.8-flash"),
    ],
    "quality": [
        ("groq", "openai/gpt-oss-120b"),
        ("gemini", "gemini-flash-latest"),
        ("groq", "openai/gpt-oss-20b"),
        ("gemini", "gemini-3.8-flash"),
    ],
}

POLICY_ALIASES = {
    "cheapest": "cheapest",
    "fastest": "fastest",
    "quality": "quality",
    "best_quality": "quality",
    "best quality": "quality",
}


def resolve_route_candidates(
    requested_model: str,
    team_policy: str,
    ab_test_config: dict[str, Any] | None = None,
) -> tuple[list[tuple[str, str]], str | None]:
    """Return ordered list of (provider, model) candidates and optional A/B variant tag."""
    ab_variant = None
    if ab_test_config and ab_test_config.get("enabled") and requested_model == "auto":
        weight_a = float(ab_test_config.get("weight_a", 0.5))
        if random.random() < weight_a:
            chosen_model = ab_test_config.get("model_a", "openai/gpt-oss-20b")
            ab_variant = "A"
        else:
            chosen_model = ab_test_config.get("model_b", "gemini-flash-latest")
            ab_variant = "B"
        provider = MODEL_TO_PROVIDER.get(chosen_model)
        if provider:
            fallback_chain = ROUTING_POLICIES.get(POLICY_ALIASES.get(team_policy, "cheapest"), ROUTING_POLICIES["cheapest"])
            deduped = [(provider, chosen_model)] + [c for c in fallback_chain if c != (provider, chosen_model)]
            return deduped, ab_variant

    if requested_model in MODEL_TO_PROVIDER:
        primary = (MODEL_TO_PROVIDER[requested_model], requested_model)
        policy_key = POLICY_ALIASES.get(team_policy, "cheapest")
        chain = [primary] + [c for c in ROUTING_POLICIES[policy_key] if c != primary]
        return chain, ab_variant

    # Unknown model or "auto" -> route by team policy
    policy_key = POLICY_ALIASES.get(team_policy, "cheapest")
    return list(ROUTING_POLICIES[policy_key]), ab_variant
