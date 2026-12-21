import pytest
from fastapi import HTTPException

from gateway.middleware.pii_redactor import redact_messages
from gateway.middleware.schema_validator import validate_json_output
from gateway.middleware.topic_filter import check_blocked_topics


def test_pii_redaction_patterns():
    messages = [
        {
            "role": "user",
            "content": (
                "Call me on +91 9876543210 or email test.user@example.com. "
                "My Aadhaar is 1234 5678 9012 and PAN is ABCDE1234F."
            ),
        }
    ]
    sanitized, found = redact_messages(messages)
    assert found is True
    text = sanitized[0]["content"]
    assert "9876543210" not in text
    assert "test.user@example.com" not in text
    assert "1234 5678 9012" not in text
    assert "ABCDE1234F" not in text
    assert "[REDACTED_PHONE]" in text
    assert "[REDACTED_EMAIL]" in text
    assert "[REDACTED_AADHAAR]" in text
    assert "[REDACTED_PAN]" in text


def test_hindi_pii_redaction():
    messages = [{"role": "user", "content": "मेरा नंबर ९८७६५४३२१० है"}]
    sanitized, found = redact_messages(messages)
    assert found is True
    assert "[REDACTED_PHONE]" in sanitized[0]["content"]


def test_blocked_topics():
    with pytest.raises(HTTPException) as exc:
        check_blocked_topics(
            [{"role": "user", "content": "Let us discuss politics today"}],
            ["politics", "gambling"],
        )
    assert exc.value.status_code == 400


def test_json_schema_validation():
    schema = {
        "type": "object",
        "properties": {"eligible": {"type": "boolean"}},
        "required": ["eligible"],
    }
    ok, err = validate_json_output('{"eligible": true}', schema)
    assert ok is True
    assert err is None

    ok, err = validate_json_output("not json", schema)
    assert ok is False
    assert err is not None
