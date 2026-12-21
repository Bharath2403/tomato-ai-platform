from difflib import SequenceMatcher


def score_response(actual: str, expected: str) -> float:
    """Compute normalized similarity score [0.0, 1.0] between actual and expected outputs."""
    a = " ".join(actual.lower().split())
    e = " ".join(expected.lower().split())
    if not e:
        return 1.0 if not a else 0.0
    if e in a:
        return 1.0
    return round(SequenceMatcher(None, a, e).ratio(), 3)
