"""ShopPilot Returns agent (Module 9A).

A DIFFERENT team, a DIFFERENT framework (Google ADK), the SAME tools: order and policy tools come from
the central MCP server (Module 8). Zero business logic copied - refund rules still live in ONE place.
"""
import os

from google.adk.agents import LlmAgent
from google.adk.agents.readonly_context import ReadonlyContext
from google.adk.tools.mcp_tool import McpToolset, StreamableHTTPConnectionParams
from google.genai import types

from shoppilot_returns.auth import auth_headers
from shoppilot_returns.pickup import pickup_slots

MCP_URL = os.environ.get("MCP_URL", "http://localhost:8090/mcp")

INSTRUCTION = """You are ShopPilot's RETURNS specialist. Customer-facing, concise, friendly.
Workflow for a return:
1. Look up the order with get_order. If it is not found, say so. Never guess order details.
2. Check the rules with search_policies and cite the source file in [brackets].
3. Only if the order is eligible AND the customer gave a reason, call create_refund_request.
4. After a refund request exists, offer courier pickup slots with pickup_slots (ask for the 6-digit PIN code).
Scope: returns and refunds ONLY. For anything else, say it is outside what you handle.
Never invent policy. If the policy search finds nothing relevant, say you don't know."""


def mcp_headers(ctx: ReadonlyContext) -> dict[str, str]:
    """ADK calls this for every MCP session: WHO we are (ID token) + FOR WHOM (the session's user_id,
    set by the application when it created the session - the model can never change it)."""
    return {**auth_headers(MCP_URL), "X-Customer-Id": ctx.user_id}


shop_tools = McpToolset(
    connection_params=StreamableHTTPConnectionParams(url=MCP_URL, timeout=30),
    tool_filter=["get_order", "search_policies", "create_refund_request"],  # least privilege: no tickets, no ETA
    header_provider=mcp_headers,
)

root_agent = LlmAgent(
    name="returns_agent",
    model=os.environ.get("RETURNS_MODEL", "gemini-3.8-flash"),
    description="ShopPilot returns specialist: return eligibility, refund requests and courier pickup.",
    instruction=INSTRUCTION,
    tools=[shop_tools, pickup_slots],
    generate_content_config=types.GenerateContentConfig(
        temperature=0, thinking_config=types.ThinkingConfig(thinking_level="low")),
)
