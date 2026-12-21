import hashlib
import math
import httpx

from gateway.config import settings

EMBEDDING_DIM = 1536


def _local_deterministic_embedding(text: str) -> list[float]:
    """Fast, zero-dependency 1536-dim hashed n-gram embedding fallback."""
    vec = [0.0] * EMBEDDING_DIM
    normalized = " ".join(text.lower().split())
    tokens = normalized.split()
    ngrams = tokens + [f"{tokens[i]} {tokens[i+1]}" for i in range(len(tokens) - 1)]
    if not ngrams:
        ngrams = [normalized]

    for gram in ngrams:
        digest = hashlib.sha256(gram.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:4], "big") % EMBEDDING_DIM
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign

    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


async def get_embedding(text: str) -> list[float]:
    """Use free Gemini embedding API (text-embedding-004) with local fallback."""
    if settings.gemini_api_key:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/gemini-embedding-001:embedContent?key={settings.gemini_api_key}",
                    json={"model": "models/gemini-embedding-001", "content": {"parts": [{"text": text}]}},
                )
                if resp.status_code == 200:
                    emb = resp.json()["embedding"]["values"]
                    if len(emb) < EMBEDDING_DIM:
                        emb.extend([0.0] * (EMBEDDING_DIM - len(emb)))
                    return emb[:EMBEDDING_DIM]
        except Exception:
            pass
    if settings.openai_api_key:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.post(
                    "https://api.openai.com/v1/embeddings",
                    headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                    json={"model": "text-embedding-3-small", "input": text},
                )
                if resp.status_code == 200:
                    return resp.json()["data"][0]["embedding"]
        except Exception:
            pass
    return _local_deterministic_embedding(text)
