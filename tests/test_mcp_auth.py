"""Module 8B: the auth layers, tested over real HTTP against the ASGI app (Google's signature check is faked)."""
import importlib

import pytest
from starlette.testclient import TestClient

from shoppilot.config import get_settings
from shoppilot.mcp_server import auth, server

AUD = "https://shoppilot-mcp.example.run.app"
AGENT = "shoppilot-agent@p.iam.gserviceaccount.com"
OPS = "shoppilot-ops@p.iam.gserviceaccount.com"
TOKENS = {  # fake "Google-verified" tokens -> their claims
    "agent-token": {"email": AGENT, "email_verified": True, "exp": 9999999999, "sub": "1", "aud": AUD},
    "ops-token": {"email": OPS, "email_verified": True, "exp": 9999999999, "sub": "2", "aud": AUD},
}


def fake_verify(token, request, audience):
    if token not in TOKENS or TOKENS[token]["aud"] != audience:
        raise ValueError("invalid token")
    return TOKENS[token]


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("MCP_AUDIENCE", AUD)
    monkeypatch.setenv("MCP_DELEGATES", AGENT)
    monkeypatch.setattr(auth.id_token, "verify_oauth2_token", fake_verify)
    get_settings.cache_clear()
    importlib.reload(server)  # rebuild the server WITH auth
    with TestClient(server.app) as c:
        yield c
    monkeypatch.setenv("MCP_AUDIENCE", "")
    get_settings.cache_clear()
    importlib.reload(server)  # back to dev mode for other tests


def call(client, token, customer, order_id):
    headers = {"Accept": "application/json, text/event-stream", "X-Customer-Id": customer}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "get_order", "arguments": {"order_id": order_id}}}
    return client.post("/mcp", json=body, headers=headers)


def test_no_token_or_bad_token_is_401(client):
    assert call(client, None, "C-7", "48213").status_code == 401
    assert call(client, "forged", "C-7", "48213").status_code == 401


def test_allow_listed_agent_may_act_for_customer(client):
    r = call(client, "agent-token", "C-7", "48213")
    assert r.status_code == 200 and '48213' in r.text and 'not found' not in r.text


def test_other_caller_cannot_claim_a_customer(client):
    r = call(client, "ops-token", "C-12", "39002")  # valid token, but ops may not act for customers
    assert r.status_code == 200 and "not found" in r.text


def test_server_refuses_to_start_without_auth_config(monkeypatch):
    monkeypatch.setenv("MCP_DEV_INSECURE", "false")
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="Refusing to start"):
        auth.auth_kwargs()
