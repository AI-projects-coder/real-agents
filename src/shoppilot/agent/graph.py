"""ShopPilot support agent as a LangGraph graph (Module 7A).

Same tools + business rules as 5B; LangGraph adds state, checkpoints (memory) and the loop.
Run:  uv run python -m shoppilot.agent.graph C-7        (C-7 = thread id; same id = same conversation)
"""
import os
import sqlite3
import sys

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.errors import GraphRecursionError
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from shoppilot.agent import tools as biz  # the business rules stay where they are
from shoppilot.agent.loop import SYSTEM
from shoppilot.config import get_settings

MAX_STEPS = 6  # max tool rounds per turn
FALLBACK = "Sorry, I couldn't complete that. I've flagged it for a human agent who will follow up."


# ---- tools: thin wrappers. The docstring IS the description the model sees ----
@tool
def get_order(order_id: str) -> dict:
    """Look up an order by its order number. Returns items, total amount (INR), status and delivery date."""
    return biz.get_order(order_id)


@tool
def get_ticket(ticket_id: str) -> dict:
    """Look up an existing support ticket by its id (format T-xxxxxxxx)."""
    return biz.get_ticket(ticket_id)


@tool
def search_policies(query: str, top_k: int = 3) -> dict:
    """Search ShopPilot's official policies (refunds, returns, shipping). Use for ANY question about rules, windows, fees or timelines."""
    return biz.search_policies(query, top_k)


@tool
def create_refund_request(order_id: str, reason: str) -> dict:
    """Create a refund request for a delivered order. Enforces the refund window and approval rules. Only call after confirming the order and the customer's reason."""
    return biz.create_refund_request(order_id, reason)


TOOLS = [get_order, get_ticket, search_policies, create_refund_request]


def make_llm():
    s = get_settings()
    return ChatGoogleGenerativeAI(
        model=s.llm_model, vertexai=True, project=s.project_id, location=s.llm_location,
        temperature=0, thinking_level="low", timeout=60, max_retries=2,
    ).bind_tools(TOOLS)


def build_graph(llm=None, checkpointer=None):
    """llm is injectable -> tests pass a fake model, production uses Gemini."""
    model = llm or make_llm()

    def agent(state: MessagesState) -> dict:
        # system prompt added per call, NOT stored in state (prompt fixes apply to old threads too)
        return {"messages": [model.invoke([SystemMessage(SYSTEM), *state["messages"]])]}

    g = StateGraph(MessagesState)
    g.add_node("agent", agent)
    g.add_node("tools", ToolNode(TOOLS))
    g.add_edge(START, "agent")
    g.add_conditional_edges("agent", tools_condition)  # tool calls -> "tools", otherwise -> END
    g.add_edge("tools", "agent")
    return g.compile(checkpointer=checkpointer)


def chat(graph, thread_id: str, text: str, verbose: bool = True) -> str:
    """One customer turn. The checkpointer loads the thread's history and saves after every step."""
    # 1 tool round = 2 supersteps (agent + tools); +2 for the final answer and the input step
    config = {"configurable": {"thread_id": thread_id}, "recursion_limit": 2 * MAX_STEPS + 2}
    try:
        for update in graph.stream({"messages": [HumanMessage(text)]}, config, stream_mode="updates"):
            for node, out in update.items():
                if not verbose:
                    continue
                for m in out["messages"]:
                    if node == "agent":
                        u = m.usage_metadata or {}
                        print(f"  [agent] input_tokens={u.get('input_tokens')} "
                              f"tool_calls={[c['name'] for c in m.tool_calls] or 'none -> final answer'}")
                    else:
                        print(f"    🔧 {m.name} -> {str(m.content)[:120]}")
    except GraphRecursionError:
        # Leave a VALID history: every open tool call gets a result, then the fallback answer
        last = graph.get_state(config).values["messages"][-1]
        cancelled = [ToolMessage("cancelled: step limit reached", tool_call_id=c["id"], name=c["name"])
                     for c in getattr(last, "tool_calls", [])]
        graph.update_state(config, {"messages": [*cancelled, AIMessage(FALLBACK)]}, as_node="agent")
        return FALLBACK
    return graph.get_state(config).values["messages"][-1].text


def main() -> None:
    os.makedirs(".data", exist_ok=True)
    saver = SqliteSaver(sqlite3.connect(".data/checkpoints.sqlite", check_same_thread=False))
    graph = build_graph(checkpointer=saver)
    thread = sys.argv[1] if len(sys.argv) > 1 else "demo"
    print(f"🛍️  ShopPilot (LangGraph)   thread={thread}   /history = show memory, /quit = exit\n")
    while True:
        try:
            msg = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not msg:
            continue
        if msg == "/quit":
            break
        if msg == "/history":
            for m in graph.get_state({"configurable": {"thread_id": thread}}).values.get("messages", []):
                calls = [c["name"] for c in getattr(m, "tool_calls", [])]
                print(f"   {m.type:5} {calls or ' '.join(m.text.split())[:80]}")
            continue
        print(f"bot> {chat(graph, thread, msg)}\n")
    # for snap in graph.get_state_history({"configurable": {"thread_id": "C-7"}}):
    #     print(snap.metadata.get("step"), snap.next, len(snap.values.get("messages", [])))



if __name__ == "__main__":
    main()
