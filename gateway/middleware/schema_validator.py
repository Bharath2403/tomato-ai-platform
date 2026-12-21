import json
from typing import Any
from jsonschema import ValidationError, validate


def extract_json_schema(response_format: dict[str, Any] | None) -> dict[str, Any] | None:
    if not response_format:
        return None
    if response_format.get("type") == "json_schema":
        js = response_format.get("json_schema", {})
        return js.get("schema") or js
    return None


def validate_json_output(content: str, schema: dict[str, Any] | None) -> tuple[bool, str | None]:
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError as exc:
        return False, f"Invalid JSON: {exc}"

    if schema:
        try:
            validate(instance=parsed, schema=schema)
        except ValidationError as exc:
            return False, f"JSON schema validation error: {exc.message}"
    return True, None


def build_repair_messages(original_messages: list[dict[str, Any]], bad_output: str, error_msg: str) -> list[dict[str, Any]]:
    return [
        *original_messages,
        {"role": "assistant", "content": bad_output},
        {
            "role": "user",
            "content": (
                f"Your previous output failed JSON validation ({error_msg}). "
                "Return ONLY valid JSON that strictly conforms to the requested schema, with no markdown fences."
            ),
        },
    ]
