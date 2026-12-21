import json
import os
import sys
from mcp.server.fastmcp import FastMCP
from mcp_server.tools import get_error_rate, get_team_spend, get_top_spenders

mcp = FastMCP("tomato-ai-platform")


@mcp.tool()
async def top_spenders(limit: int = 5) -> str:
    """Get the top spending teams on the Tomato AI Platform."""
    return json.dumps(await get_top_spenders(limit), indent=2)


@mcp.tool()
async def team_spend(team_name: str, hours: int = 24) -> str:
    """Get spend in INR and request count for a specific team over the last N hours."""
    return json.dumps(await get_team_spend(team_name, hours), indent=2)


@mcp.tool()
async def platform_error_rate(hours: int = 24) -> str:
    """Get overall platform error rate over the last N hours."""
    return json.dumps(await get_error_rate(hours), indent=2)


if __name__ == "__main__":
    transport = os.getenv("MCP_TRANSPORT", "stdio")
    if "--sse" in sys.argv:
        transport = "sse"
    mcp.run(transport=transport)
