"""MCP -> LangChain tool adapter (Module 8A), ~50 lines, so you see what adapter libraries do.

Each tool call opens a short MCP session over streamable HTTP (stateless server -> any instance can answer).
"""
import asyncio
import json

import httpx2
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import StructuredTool
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def _session_call(url: str, headers: dict, method: str, *args):
    async with httpx2.AsyncClient(headers=headers, timeout=30) as http:
        async with streamable_http_client(url, http_client=http) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return await getattr(session, method)(*args)


def _headers(config: RunnableConfig | None) -> dict:
    customer_id = ((config or {}).get("configurable") or {}).get("customer_id")
    return {"X-Customer-Id": customer_id} if customer_id else {}


def _to_python(result) -> dict:
    text = "\n".join(c.text for c in result.content if hasattr(c, "text"))
    if result.is_error:
        return {"error": text}
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {"result": text}


def load_mcp_tools(url: str) -> list[StructuredTool]:
    """Discover the server's tools ONCE at startup and wrap each as a LangChain tool."""
    listed = asyncio.run(_session_call(url, {}, "list_tools"))

    def make(spec) -> StructuredTool:
        def call(config: RunnableConfig, **kwargs) -> dict:
            result = asyncio.run(_session_call(url, _headers(config), "call_tool", spec.name, kwargs))
            return _to_python(result)

        return StructuredTool.from_function(func=call, name=spec.name, description=spec.description,
                                            args_schema=spec.input_schema)

    return [make(t) for t in listed.tools]
