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
from functools import lru_cache
from urllib.parse import urlsplit

import google.auth
from google.auth import impersonated_credentials
from google.auth.transport.requests import Request
from google.oauth2 import id_token

from shoppilot.config import get_settings


@lru_cache  # one credentials object per audience: it caches the token and refreshes it before expiry
def _id_token_credentials(audience: str, impersonate: str):
    if impersonate:  # laptop: YOUR login mints a token AS the agent SA (needs Token Creator on that SA)
        source, _ = google.auth.default()
        target = impersonated_credentials.Credentials(
            source_credentials=source, target_principal=impersonate,
            target_scopes=["https://www.googleapis.com/auth/cloud-platform"])
        return impersonated_credentials.IDTokenCredentials(target, target_audience=audience, include_email=True)
    return id_token.fetch_id_token_credentials(audience, Request())  # on Cloud Run/GKE: the metadata server


def _auth_headers(url: str) -> dict:
    """Remote (https) server or impersonation configured -> send 'Authorization: Bearer <ID token>'."""
    s = get_settings()
    if not (url.startswith("https://") or s.mcp_impersonate):
        return {}  # plain local dev server
    parts = urlsplit(url)
    creds = _id_token_credentials(f"{parts.scheme}://{parts.netloc}", s.mcp_impersonate)  # aud = server URL
    if not creds.valid:
        creds.refresh(Request())
    return {"Authorization": f"Bearer {creds.token}"}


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
    listed = asyncio.run(_session_call(url, _auth_headers(url), "list_tools"))

    def make(spec) -> StructuredTool:
        def call(config: RunnableConfig, **kwargs) -> dict:
            headers = {**_auth_headers(url), **_headers(config)}  # WHO is calling + for WHICH customer
            result = asyncio.run(_session_call(url, headers, "call_tool", spec.name, kwargs))
            return _to_python(result)

        return StructuredTool.from_function(func=call, name=spec.name, description=spec.description,
                                            args_schema=spec.input_schema)

    return [make(t) for t in listed.tools]
