import re
from typing import Any
from fastapi import HTTPException


def check_blocked_topics(messages: list[dict[str, Any]], blocked_topics: list[str] | None) -> None:
    if not blocked_topics:
        return

    combined_parts: list[str] = []
    for msg in messages:
        content = msg.get("content")
        if isinstance(content, str):
            combined_parts.append(content)
        elif isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    combined_parts.append(part["text"])

    full_text = " ".join(combined_parts).lower()
    for topic in blocked_topics:
        clean_topic = topic.strip().lower()
        if not clean_topic:
            continue
        if re.search(rf"\b{re.escape(clean_topic)}\b", full_text):
            raise HTTPException(
                status_code=400,
                detail={
                    "error": {
                        "message": f"Request blocked by team policy: topic '{topic}' is not allowed.",
                        "type": "policy_violation",
                        "code": "blocked_topic",
                    }
                },
            )
