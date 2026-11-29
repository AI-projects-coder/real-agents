from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from shoppilot.agent import graph as G


def fake_llm(*replies):
    return GenericFakeChatModel(messages=iter(replies))


def tool_call(i: int) -> AIMessage:
    return AIMessage("", tool_calls=[{"name": "get_order", "args": {"order_id": "48213"}, "id": f"call-{i}"}])


def state(g, thread):
    return g.get_state({"configurable": {"thread_id": thread}}).values


def test_tool_then_answer_and_memory_per_thread():
    g = G.build_graph(llm=fake_llm(tool_call(1), AIMessage("Order 48213 was delivered."), AIMessage("You asked about 48213.")),
                      checkpointer=InMemorySaver())
    assert G.chat(g, "t1", "Where is 48213?", verbose=False) == "Order 48213 was delivered."
    assert G.chat(g, "t1", "What did I ask?", verbose=False) == "You asked about 48213."
    assert len(state(g, "t1")["messages"]) == 6  # human, ai(tool call), tool, ai, human, ai
    assert state(g, "t2") == {}                   # other thread = other customer = empty


def test_step_limit_leaves_valid_history(monkeypatch):
    monkeypatch.setattr(G, "MAX_STEPS", 1)
    g = G.build_graph(llm=fake_llm(tool_call(1), tool_call(2), tool_call(3)), checkpointer=InMemorySaver())
    assert G.chat(g, "t1", "loop forever", verbose=False) == G.FALLBACK
    msgs = state(g, "t1")["messages"]
    asked = {c["id"] for m in msgs if m.type == "ai" for c in m.tool_calls}
    answered = {m.tool_call_id for m in msgs if m.type == "tool"}
    assert asked == answered  # every tool call has a result -> the next turn won't break
    assert msgs[-1].text == G.FALLBACK
