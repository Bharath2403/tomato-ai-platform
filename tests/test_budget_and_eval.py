from eval_runner.runner import render_template
from eval_runner.scorer import score_response
from gateway.config import compute_cost_inr
from gateway.middleware.schema_validator import build_repair_messages, extract_json_schema


def test_compute_cost_inr():
    # 1000 input + 1000 output tokens for openai/gpt-oss-20b (0.004 + 0.007)
    cost = compute_cost_inr("groq", "openai/gpt-oss-20b", 1000, 1000)
    assert cost == 0.011

    # Fallback rate for unknown model
    unknown_cost = compute_cost_inr("unknown", "unknown-model", 1000, 1000)
    assert unknown_cost == 0.08


def test_eval_scorer_and_template():
    rendered = render_template("Hello {{name}}, order {{id}}", {"name": "Aarav", "id": "12345"})
    assert rendered == "Hello Aarav, order 12345"

    assert score_response("Yes, your order is eligible for a refund.", "eligible") == 1.0
    assert 0.0 <= score_response("Completely unrelated text", "eligible") < 0.5


def test_schema_repair_helpers():
    schema = extract_json_schema({"type": "json_schema", "json_schema": {"schema": {"type": "object"}}})
    assert schema == {"type": "object"}

    repaired = build_repair_messages([{"role": "user", "content": "Give JSON"}], "{bad", "Invalid JSON")
    assert len(repaired) == 3
    assert "Invalid JSON" in repaired[-1]["content"]
