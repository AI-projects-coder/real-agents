from a2a.types import AgentCard, Artifact, Part, StreamResponse, Task, TaskState, TaskStatus
from langchain_core.tools import tool

from shoppilot.agent import a2a_tools, graph
from shoppilot.config import get_settings

CARD = AgentCard(name="returns_agent", description="Returns specialist.")


def test_task_result_is_flattened_for_the_model():
    task = Task(id="t1", status=TaskStatus(state=TaskState.TASK_STATE_COMPLETED),
                artifacts=[Artifact(artifact_id="a1", parts=[Part(text="Refund approved.")])])
    assert a2a_tools._result(CARD, StreamResponse(task=task)) == {
        "agent": "returns_agent", "state": "TASK_STATE_COMPLETED", "reply": "Refund approved."}


def test_delegate_sends_customer_from_config_and_survives_outage(monkeypatch):
    async def fake_card(url):
        return CARD
    sent = {}

    async def fake_send(card, headers, context_id, text):
        sent.update(headers=headers, context_id=context_id, text=text)
        return {"state": "TASK_STATE_COMPLETED", "reply": "ok"}

    monkeypatch.setattr(a2a_tools, "_fetch_card", fake_card)
    monkeypatch.setattr(a2a_tools, "_send", fake_send)
    delegate = a2a_tools.load_a2a_agent("http://localhost:8001")
    assert delegate.name == "ask_returns_agent"
    delegate.invoke({"request": "return 48213, kettle leaks"},
                    config={"configurable": {"customer_id": "C-7", "thread_id": "t9"}})
    assert sent["headers"] == {"X-Customer-Id": "C-7"} and sent["context_id"] == "support-t9"

    async def down(*a):
        raise ConnectionError("refused")
    monkeypatch.setattr(a2a_tools, "_send", down)
    assert "unavailable" in delegate.invoke({"request": "x"}, config={"configurable": {}})["error"]


def test_refunds_are_delegated_not_done_locally(monkeypatch):
    @tool
    def ask_returns_agent(request: str) -> str:
        """fake delegate"""
        return "ok"

    monkeypatch.setenv("RETURNS_AGENT_URL", "http://localhost:8001")
    monkeypatch.setattr(graph, "load_a2a_agent", lambda url: ask_returns_agent)
    get_settings.cache_clear()
    names = [t.name for t in graph.load_tools()]
    assert "create_refund_request" not in names and "ask_returns_agent" in names
