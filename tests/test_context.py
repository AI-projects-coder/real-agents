from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver

from shoppilot.agent import graph as G
from shoppilot.agent import memory


class FakeModel:
    """Returns scripted replies and records every prompt it was sent."""

    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    def invoke(self, prompt):
        self.prompts.append(prompt)
        reply = self.replies.pop(0)
        return AIMessage(reply) if isinstance(reply, str) else reply


def test_split_point_never_separates_tool_call_and_result():
    msgs = [HumanMessage("a"), AIMessage("", tool_calls=[{"name": "get_order", "args": {}, "id": "1"}]),
            ToolMessage("{}", tool_call_id="1"), AIMessage("x"), HumanMessage("b"), AIMessage("y"),
            HumanMessage("c"), AIMessage("z")]
    assert G.split_point(msgs, keep_turns=2) == 4      # cut right before the 2nd-to-last HUMAN message
    assert G.split_point(msgs[:2], keep_turns=2) == 0  # too short -> nothing to summarise


def test_old_turns_are_summarised_and_summary_is_used(monkeypatch):
    monkeypatch.setattr(G, "SUMMARY_TRIGGER_TOKENS", 1)  # summarise as soon as possible
    llm = FakeModel("answer 1", "answer 2", "answer 3", "answer 4")
    summarizer = FakeModel("SUMMARY-A", "SUMMARY-B")
    g = G.build_graph(llm=llm, summarizer=summarizer, checkpointer=InMemorySaver())
    for text in ["turn 1", "turn 2", "turn 3"]:
        G.chat(g, "t1", text, verbose=False)

    state = g.get_state({"configurable": {"thread_id": "t1"}}).values
    assert [m.text for m in state["messages"] if m.type == "human"] == ["turn 2", "turn 3"]  # last 2 kept
    assert state["summary"] == "SUMMARY-A"  # turn 1 was folded into the summary after turn 3
    G.chat(g, "t1", "turn 4", verbose=False)
    assert "SUMMARY-A" in llm.prompts[-1][0].content  # the summary reached the system prompt


def test_long_term_memory_uses_customer_from_config(monkeypatch):
    saved = []
    monkeypatch.setattr(memory, "save", lambda cid, fact: saved.append((cid, fact)) or {"saved": True})
    monkeypatch.setattr(memory, "load", lambda cid: ["prefers replies in Hindi"])
    call = AIMessage("", tool_calls=[{"name": "remember_fact", "args": {"fact": "lives in Pune"}, "id": "m1"}])
    llm = FakeModel(call, "Noted!")
    g = G.build_graph(llm=llm, summarizer=FakeModel(), checkpointer=InMemorySaver())

    assert G.chat(g, "t1", "I live in Pune", customer_id="C-7", verbose=False) == "Noted!"
    assert saved == [("C-7", "lives in Pune")]                     # customer id came from OUR config
    assert "prefers replies in Hindi" in llm.prompts[0][0].content  # earlier facts were in the prompt


def test_remember_without_customer_saves_nothing(monkeypatch):
    monkeypatch.setattr(memory, "save", lambda *a: (_ for _ in ()).throw(AssertionError("must not save")))
    assert "error" in G.remember_fact.invoke({"fact": "x"}, config={"configurable": {}})
