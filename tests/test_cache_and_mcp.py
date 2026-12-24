import math

from gateway.cache.embeddings import EMBEDDING_DIM, _local_deterministic_embedding
from gateway.cache.semantic_cache import compute_prompt_hash, extract_user_query, is_cacheable
from gateway.routing.router import resolve_route_candidates


def test_local_embedding_normalized():
    vec = _local_deterministic_embedding("Refund for order 12345")
    assert len(vec) == EMBEDDING_DIM
    norm = math.sqrt(sum(x * x for x in vec))
    assert abs(norm - 1.0) < 1e-6


def test_semantic_cache_bypass_invariants():
    base_msgs = [{"role": "user", "content": "What is your return policy?"}]
    assert is_cacheable({"messages": base_msgs, "temperature": 0.0}, pii_redacted=False) is True
    assert is_cacheable({"messages": base_msgs}, pii_redacted=False) is True

    # Must bypass on PII, tools, JSON schema, or high temperature
    assert is_cacheable({"messages": base_msgs, "temperature": 0.0}, pii_redacted=True) is False
    assert is_cacheable({"messages": base_msgs, "tools": [{"type": "function"}]}, pii_redacted=False) is False
    assert is_cacheable({"messages": base_msgs, "response_format": {"type": "json_schema"}}, pii_redacted=False) is False
    assert is_cacheable({"messages": base_msgs, "temperature": 0.8}, pii_redacted=False) is False


def test_prompt_hash_isolation_and_query_extraction():
    m1 = [{"role": "system", "content": "Prompt A"}, {"role": "user", "content": "Hello"}]
    m2 = [{"role": "system", "content": "Prompt B"}, {"role": "user", "content": "Hello"}]
    assert compute_prompt_hash(m1, "auto") != compute_prompt_hash(m2, "auto")
    assert extract_user_query(m1) == "Hello"


def test_ab_routing_split():
    ab_a = {"enabled": True, "model_a": "openai/gpt-oss-20b", "model_b": "gemini-flash-latest", "weight_a": 1.0}
    cands_a, var_a = resolve_route_candidates("auto", "cheapest", ab_a)
    assert var_a == "A"
    assert cands_a[0] == ("groq", "openai/gpt-oss-20b")

    ab_b = {"enabled": True, "model_a": "openai/gpt-oss-20b", "model_b": "gemini-flash-latest", "weight_a": 0.0}
    cands_b, var_b = resolve_route_candidates("auto", "cheapest", ab_b)
    assert var_b == "B"
    assert cands_b[0] == ("gemini", "gemini-flash-latest")
