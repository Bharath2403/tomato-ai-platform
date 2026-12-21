from typing import Any

MOCK_ORDERS: dict[str, dict[str, Any]] = {
    "12345": {
        "order_id": "12345",
        "customer_name": "Aarav Sharma",
        "item": "Tomato Bass Wireless Headphones",
        "amount_inr": 2499.0,
        "status": "delivered",
        "days_since_delivery": 5,
        "refunded": False,
    },
    "67890": {
        "order_id": "67890",
        "customer_name": "Priya Nair",
        "item": "Smart Fitness Band",
        "amount_inr": 1999.0,
        "status": "delivered",
        "days_since_delivery": 45,
        "refunded": False,
    },
    "11111": {
        "order_id": "11111",
        "customer_name": "Rohan Verma",
        "item": "USB-C Fast Charger",
        "amount_inr": 899.0,
        "status": "in_transit",
        "days_since_delivery": 0,
        "refunded": False,
    },
}

REFUNDS_ISSUED: list[dict[str, Any]] = []
