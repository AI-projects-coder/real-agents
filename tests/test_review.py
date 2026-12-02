"""Module 10A: a human gate in front of risky tools - pause, survive a restart, resume (approve / reject)."""
import sqlite3

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langgraph.checkpoint.sqlite import SqliteSaver

from shoppilot.agent import graph as G

REFUND = AIMessage("", tool_calls=[{"name": "create_refund_request", "id": "r1",
                                    "args": {"order_id": "51877", "reason": "screen cracked"}}])
LOOKUP = AIMessage("", tool_calls=[{"name": "get_order", "id": "g1", "args": {"order_id": "48213"}}])


@pytest.fixture
def refunds(monkeypatch):
    done = []
    monkeypatch.setattr(G.biz, "create_refund_request", lambda o, r: done.append(o) or {"status": "approved"})
    monkeypatch.setattr(G.biz, "get_order", lambda o: {"order_id": o, "status": "delivered"})
    monkeypatch.setattr(G.memory, "load", lambda customer_id: [])  # no real Firestore in unit tests
    return done


def build(saver, *replies):
    return G.build_graph(llm=GenericFakeChatModel(messages=iter(replies)), checkpointer=saver, review=True)


def test_refund_waits_for_approval_and_survives_a_restart(tmp_path, refunds):
    db = str(tmp_path / "cp.sqlite")
    g1 = build(SqliteSaver(sqlite3.connect(db, check_same_thread=False)), REFUND)
    assert G.chat(g1, "t", "refund 51877, screen cracked", customer_id="C-12", verbose=False) == G.PAUSED
    assert refunds == []                                                  # nothing ran yet
    assert G.pending_review(g1, "t")["actions"][0]["tool"] == "create_refund_request"
    assert G.chat(g1, "t", "hello?", verbose=False) == G.PAUSED          # can't talk past a pending decision

    # "restart": a brand-new graph object, same database file -> the pause is still there
    g2 = build(SqliteSaver(sqlite3.connect(db, check_same_thread=False)), AIMessage("Refund approved."))
    assert G.pending_review(g2, "t") is not None
    assert G.chat(g2, "t", None, customer_id="C-12", verbose=False, resume={"approved": True}) == "Refund approved."
    assert refunds == ["51877"]                                           # ran exactly once, after approval
    assert G.pending_review(g2, "t") is None


def test_rejected_action_never_runs_and_the_model_is_told_why(tmp_path, refunds):
    g = build(SqliteSaver(sqlite3.connect(str(tmp_path / "cp.sqlite"), check_same_thread=False)),
              REFUND, AIMessage("Sorry, I couldn't create that refund."))
    G.chat(g, "t", "refund 51877", verbose=False)
    G.chat(g, "t", None, verbose=False, resume={"approved": False, "reason": "photo evidence needed"})
    assert refunds == []
    tool_msg = [m for m in g.get_state({"configurable": {"thread_id": "t"}}).values["messages"] if m.type == "tool"][0]
    assert "REJECTED" in tool_msg.content and "photo evidence needed" in tool_msg.content


def test_read_only_tools_never_pause(tmp_path, refunds):
    g = build(SqliteSaver(sqlite3.connect(str(tmp_path / "cp.sqlite"), check_same_thread=False)),
              LOOKUP, AIMessage("Delivered."))
    assert G.chat(g, "t", "where is 48213?", verbose=False) == "Delivered."


def test_unknown_tools_need_review_by_default():
    assert G.needs_review({"name": "some_new_tool"}) and not G.needs_review({"name": "get_order"})
