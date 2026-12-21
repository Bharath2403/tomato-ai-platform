import uuid
from typing import Any
from agent.mock_db import MOCK_ORDERS, REFUNDS_ISSUED

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "lookup_order",
            "description": "Look up an order by its order_id in the Tomato orders database.",
            "parameters": {
                "type": "object",
                "properties": {"order_id": {"type": "string", "description": "Order ID such as 12345"}},
                "required": ["order_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_refund_eligibility",
            "description": "Check whether an order is eligible for a refund under Tomato's 30-day policy.",
            "parameters": {
                "type": "object",
                "properties": {"order_id": {"type": "string"}},
                "required": ["order_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "process_refund",
            "description": "Issue a refund in INR for an eligible order.",
            "parameters": {
                "type": "object",
                "properties": {
                    "order_id": {"type": "string"},
                    "amount_inr": {"type": "number"},
                },
                "required": ["order_id", "amount_inr"],
            },
        },
    },
]


def execute_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    order_id = str(args.get("order_id", "")).lstrip("#")
    if name == "lookup_order":
        order = MOCK_ORDERS.get(order_id)
        return order if order else {"error": f"Order {order_id} not found"}

    if name == "check_refund_eligibility":
        order = MOCK_ORDERS.get(order_id)
        if not order:
            return {"eligible": False, "reason": "Order not found"}
        if order["refunded"]:
            return {"eligible": False, "reason": "Order already refunded"}
        if order["status"] != "delivered":
            return {"eligible": False, "reason": f"Order status is {order['status']}, not delivered"}
        if order["days_since_delivery"] > 30:
            return {"eligible": False, "reason": "Outside 30-day return window"}
        return {"eligible": True, "reason": "Within 30-day return window", "max_refund_inr": order["amount_inr"]}

    if name == "process_refund":
        order = MOCK_ORDERS.get(order_id)
        if not order:
            return {"success": False, "reason": "Order not found"}
        refund_id = f"RF-{uuid.uuid4().hex[:6].upper()}"
        order["refunded"] = True
        record = {"refund_id": refund_id, "order_id": order_id, "amount_inr": args.get("amount_inr", order["amount_inr"])}
        REFUNDS_ISSUED.append(record)
        return {"success": True, **record}

    return {"error": f"Unknown tool: {name}"}
