from gateway.routing.fallback import parse_chaos_provider
from gateway.routing.router import resolve_route_candidates


def test_auto_routing_policies():
    cheapest, _ = resolve_route_candidates("auto", "cheapest")
    assert cheapest[0] == ("gemini", "gemini-3.8-flash")

    fastest, _ = resolve_route_candidates("auto", "fastest")
    assert fastest[0] == ("groq", "llama-3.1-8b-instant")

    quality, _ = resolve_route_candidates("auto", "best quality")
    assert quality[0] == ("groq", "llama-3.3-70b-versatile")

    unknown, _ = resolve_route_candidates("some-unknown-model", "fastest")
    assert unknown[0] == ("groq", "llama-3.1-8b-instant")


def test_chaos_header_parsing():
    assert parse_chaos_provider("fail-provider=groq") == "groq"
    assert parse_chaos_provider("fail-provider=gemini") == "gemini"
    assert parse_chaos_provider(None) is None
