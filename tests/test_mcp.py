import asyncio
from types import SimpleNamespace

from shoppilot.agent import mcp_tools
from shoppilot.mcp_server import server


def ctx(customer=None):
    return SimpleNamespace(headers={"x-customer-id": customer} if customer else {}, request_id="test")


def test_customer_sees_only_own_orders():
    assert server.get_order("48213", ctx("C-7"))["order_id"] == "48213"
    assert "error" in server.get_order("39002", ctx("C-7"))   # belongs to C-12
    assert "error" in server.get_order("48213", ctx())        # no customer -> nothing


def test_refund_for_someone_elses_order_is_refused(monkeypatch):
    monkeypatch.setattr(server.biz, "create_refund_request", lambda *a: (_ for _ in ()).throw(AssertionError("must not run")))
    assert "error" in server.create_refund_request("39002", "broken", ctx("C-7"))


def test_tool_schemas_hide_ctx():
    tools = {t.name: t for t in asyncio.run(server.mcp.list_tools())}
    assert set(tools) == {"get_order", "get_ticket", "search_policies", "create_refund_request", "get_shipping_eta"}
    assert "ctx" not in tools["get_order"].input_schema["properties"]
    assert tools["get_order"].annotations.read_only_hint is True


def test_adapter_converts_results_and_headers():
    ok = SimpleNamespace(is_error=False, content=[SimpleNamespace(text='{"status": "shipped"}')])
    bad = SimpleNamespace(is_error=True, content=[SimpleNamespace(text="validation error")])
    assert mcp_tools._to_python(ok) == {"status": "shipped"}
    assert mcp_tools._to_python(bad) == {"error": "validation error"}
    assert mcp_tools._headers({"configurable": {"customer_id": "C-7"}}) == {"X-Customer-Id": "C-7"}
    assert mcp_tools._headers(None) == {}
