from gateway.routing.fallback import parse_chaos_provider
from gateway.routing.router import resolve_route_candidates


def test_auto_routing_policies():
    cheapest, _ = resolve_route_candidates("auto", "cheapest")
    assert cheapest[0] == ("gemini", "gemini-flash-latest")

    fastest, _ = resolve_route_candidates("auto", "fastest")
    assert fastest[0] == ("groq", "openai/gpt-oss-20b")

    quality, _ = resolve_route_candidates("auto", "best quality")
    assert quality[0] == ("groq", "openai/gpt-oss-120b")

    unknown, _ = resolve_route_candidates("some-unknown-model", "fastest")
    assert unknown[0] == ("groq", "openai/gpt-oss-20b")


def test_chaos_header_parsing():
    assert parse_chaos_provider("fail-provider=groq") == "groq"
    assert parse_chaos_provider("fail-provider=gemini") == "gemini"
    assert parse_chaos_provider(None) is None
