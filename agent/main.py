import asyncio
import json
import os
import sys
import httpx

from agent.tools import TOOL_DEFINITIONS, execute_tool

GATEWAY_URL = os.getenv("GATEWAY_PUBLIC_URL", "http://localhost:8000")
AGENT_API_KEY = os.getenv("TOMATO_AGENT_API_KEY", "")


async def run_refund_agent(user_message: str, api_key: str) -> str:
    messages = [
        {
            "role": "system",
            "content": (
                "You are Tomato's helpful refund-resolution agent. "
                "Always look up the order, check refund eligibility, and process the refund if eligible."
            ),
        },
        {"role": "user", "content": user_message},
    ]

    async with httpx.AsyncClient(timeout=60.0) as client:
        for _ in range(6):
            resp = await client.post(
                f"{GATEWAY_URL}/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={"model": "auto", "messages": messages, "tools": TOOL_DEFINITIONS},
            )
            resp.raise_for_status()
            data = resp.json()
            msg = data["choices"][0]["message"]
            messages.append(msg)

            tool_calls = msg.get("tool_calls") or []
            if not tool_calls:
                return msg.get("content") or ""

            for tc in tool_calls:
                fn_name = tc["function"]["name"]
                fn_args = json.loads(tc["function"]["arguments"] or "{}")
                result = execute_tool(fn_name, fn_args)
                print(f"  [Tool] {fn_name}({fn_args}) -> {result}")
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc["id"],
                        "content": json.dumps(result),
                    }
                )
    return "Max tool iterations reached."


if __name__ == "__main__":
    key = AGENT_API_KEY or (sys.argv[1] if len(sys.argv) > 1 else "")
    if not key:
        print("Usage: TOMATO_AGENT_API_KEY=tom_xxx python -m agent.main")
        sys.exit(1)
    query = " ".join(sys.argv[2:]) if len(sys.argv) > 2 else "Hi, I want a refund for order #12345 please."
    print(f"User: {query}")
    reply = asyncio.run(run_refund_agent(query, key))
    print(f"Agent: {reply}")
