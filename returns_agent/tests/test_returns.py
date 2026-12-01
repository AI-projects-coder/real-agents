import datetime as dt
from types import SimpleNamespace

from shoppilot_returns import agent
from shoppilot_returns.pickup import pickup_slots


def test_pickup_slots_validates_pincode_and_skips_sundays():
    assert "error" in pickup_slots("4110")
    slots = pickup_slots("411001")["slots"]
    assert slots and all(dt.date.fromisoformat(s.split()[0]).weekday() != 6 for s in slots)


def test_customer_comes_from_session_user_not_model(monkeypatch):
    monkeypatch.setattr(agent, "MCP_URL", "http://localhost:8090/mcp")  # local -> no token
    assert agent.mcp_headers(SimpleNamespace(user_id="C-7")) == {"X-Customer-Id": "C-7"}


def test_least_privilege_tool_selection():
    assert agent.shop_tools.tool_filter == ["get_order", "search_policies", "create_refund_request"]
    assert agent.root_agent.name == "returns_agent"
