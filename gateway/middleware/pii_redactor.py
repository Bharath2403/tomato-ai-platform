import re
from typing import Any

PII_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
    ("AADHAAR", re.compile(r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b"), "[REDACTED_AADHAAR]"),
    ("PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), "[REDACTED_PAN]"),
    ("PHONE", re.compile(r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{9}(?!\d)"), "[REDACTED_PHONE]"),
    # Hindi / Devanagari & transliterated PII patterns (Bonus)
    ("HINDI_AADHAAR", re.compile(r"[०-९]{4}[\s-]?[०-९]{4}[\s-]?[०-९]{4}"), "[REDACTED_AADHAAR]"),
    ("HINDI_PHONE", re.compile(r"[०-९]{10}"), "[REDACTED_PHONE]"),
    (
        "TRANSLIT_PHONE",
        re.compile(r"(?i)(?:mera|my|फ़ोन|मोबाइल)\s+(?:phone|mobile|number|नंबर)\s+(?:hai|is|हैं|:)\s*\d{10}"),
        "[REDACTED_PHONE]",
    ),
]


def redact_text(text: str) -> tuple[str, bool]:
    redacted = text
    found = False
    for _, pattern, replacement in PII_PATTERNS:
        new_text, count = pattern.subn(replacement, redacted)
        if count > 0:
            found = True
            redacted = new_text
    return redacted, found


def redact_messages(messages: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], bool]:
    any_redacted = False
    sanitized: list[dict[str, Any]] = []
    for msg in messages:
        msg_copy = dict(msg)
        content = msg_copy.get("content")
        if isinstance(content, str):
            new_content, found = redact_text(content)
            msg_copy["content"] = new_content
            any_redacted = any_redacted or found
        elif isinstance(content, list):
            new_parts = []
            for part in content:
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    new_txt, found = redact_text(part["text"])
                    new_parts.append({**part, "text": new_txt})
                    any_redacted = any_redacted or found
                else:
                    new_parts.append(part)
            msg_copy["content"] = new_parts
        sanitized.append(msg_copy)
    return sanitized, any_redacted
