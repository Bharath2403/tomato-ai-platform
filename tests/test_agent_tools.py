from agent.mock_db import MOCK_ORDERS
from agent.tools import execute_tool


def test_lookup_order():
    res = execute_tool("lookup_order", {"order_id": "#12345"})
    assert res["order_id"] == "12345"
    assert res["amount_inr"] == 2499.0

    missing = execute_tool("lookup_order", {"order_id": "99999"})
    assert "error" in missing


def test_refund_eligibility_rules():
    # Eligible: delivered 5 days ago (within 30-day window)
    ok = execute_tool("check_refund_eligibility", {"order_id": "12345"})
    assert ok["eligible"] is True

    # Ineligible: delivered 45 days ago
    too_old = execute_tool("check_refund_eligibility", {"order_id": "67890"})
    assert too_old["eligible"] is False

    # Ineligible: still in transit
    in_transit = execute_tool("check_refund_eligibility", {"order_id": "11111"})
    assert in_transit["eligible"] is False


def test_process_refund_and_idempotency():
    original_state = MOCK_ORDERS["12345"]["refunded"]
    try:
        MOCK_ORDERS["12345"]["refunded"] = False
        res = execute_tool("process_refund", {"order_id": "12345", "amount_inr": 2499.0})
        assert res["success"] is True
        assert res["refund_id"].startswith("RF-")

        # Second eligibility check must now be rejected
        after = execute_tool("check_refund_eligibility", {"order_id": "12345"})
        assert after["eligible"] is False
    finally:
        MOCK_ORDERS["12345"]["refunded"] = original_state
