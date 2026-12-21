import asyncio
import httpx

BASE_URL = "http://localhost:8000"


async def seed() -> None:
    async with httpx.AsyncClient(timeout=15.0) as client:
        teams = [
            {"name": "customer-support", "routing_policy": "cheapest", "budget_inr": 500.0, "rpm_limit": 120},
            {"name": "checkout-ai", "routing_policy": "fastest", "budget_inr": 1000.0, "rpm_limit": 200},
            {"name": "fraud-risk", "routing_policy": "quality", "budget_inr": 1500.0, "rpm_limit": 60},
        ]
        created_keys = {}
        for t in teams:
            r = await client.post(f"{BASE_URL}/api/control/teams", json=t)
            if r.status_code in (200, 201):
                data = r.json()
                created_keys[t["name"]] = data.get("api_key")
                print(f"Created team {t['name']} -> key: {data.get('api_key')}")

        # Seed Prompt v1 and v2
        await client.post(
            f"{BASE_URL}/api/control/prompts",
            json={
                "name": "refund_handler",
                "template": "Answer refund query concisely: {{input}}",
                "variables": ["input"],
                "activate": True,
            },
        )
        await client.post(
            f"{BASE_URL}/api/control/prompts",
            json={
                "name": "refund_handler",
                "template": "You are Tomato Support. Verify 30-day policy and answer politely: {{input}}",
                "variables": ["input"],
                "activate": False,
            },
        )

        # Seed Eval Dataset
        await client.post(
            f"{BASE_URL}/api/control/prompts/datasets",
            json={
                "name": "refund-basics",
                "items": [
                    {"input": "Order delivered 5 days ago, can I get a refund?", "expected_output": "eligible"},
                    {"input": "Order delivered 45 days ago, can I get a refund?", "expected_output": "not eligible"},
                ],
            },
        )
        print("Seeded prompts and eval dataset successfully.")


if __name__ == "__main__":
    asyncio.run(seed())
