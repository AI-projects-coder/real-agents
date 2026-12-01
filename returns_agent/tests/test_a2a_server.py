"""The returns agent's A2A front door (Module 9B). No model calls: auth rejects or the card is static."""
import importlib
import sys

import pytest
from starlette.testclient import TestClient

AUD = "https://returns.example.run.app"
SUPPORT = "shoppilot-agent@p.iam.gserviceaccount.com"


def load_server(monkeypatch, **env):
    for k in ("RETURNS_AUDIENCE", "RETURNS_DEV_INSECURE", "RETURNS_DELEGATES"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    sys.modules.pop("shoppilot_returns.a2a_server", None)
    return importlib.import_module("shoppilot_returns.a2a_server")


def rpc(client, headers):
    return client.post("/", json={"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": {}}, headers=headers)


def test_refuses_to_start_without_auth_config(monkeypatch):
    with pytest.raises(RuntimeError, match="Refusing to start"):
        load_server(monkeypatch)


def test_card_is_public_but_tasks_need_a_customer(monkeypatch):
    server = load_server(monkeypatch, RETURNS_DEV_INSECURE="true")
    with TestClient(server.app) as client:  # `with` runs startup: to_a2a registers its routes there
        assert client.get("/.well-known/agent-card.json").json()["name"] == "returns_agent"
        assert rpc(client, {}).status_code == 401


def test_only_allow_listed_agents_may_delegate(monkeypatch):
    server = load_server(monkeypatch, RETURNS_AUDIENCE=AUD, RETURNS_DELEGATES=SUPPORT)
    fake = {"support": {"email": SUPPORT}, "ops": {"email": "shoppilot-ops@p.iam.gserviceaccount.com"}}

    def verify(token, request, audience):
        if token not in fake or audience != AUD:
            raise ValueError("bad token")
        return fake[token]

    monkeypatch.setattr(server.id_token, "verify_oauth2_token", verify)
    with TestClient(server.app) as client:
        assert rpc(client, {"X-Customer-Id": "C-7"}).status_code == 401                                 # no token
        assert rpc(client, {"Authorization": "Bearer ops", "X-Customer-Id": "C-7"}).status_code == 401  # not allowed
        ok = rpc(client, {"Authorization": "Bearer support", "X-Customer-Id": "C-7"})
        assert ok.status_code == 200 and "error" in ok.json()  # past auth: A2A itself rejects our empty params
