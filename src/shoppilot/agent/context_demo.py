"""Measure context growth over a long conversation: summary OFF vs ON (Module 7B).

  uv run python -m shoppilot.agent.context_demo
"""
from langgraph.checkpoint.memory import InMemorySaver

from shoppilot.agent import graph as G

TURNS = [
    "Hi, where is my order 60415?",
    "What items were in it?",
    "How much is express shipping?",
    "Can I cancel it before it ships?",
    "Please also check order 48213.",
    "The kettle in it arrived broken. What's the return policy for a defective item?",
    "Is there a return fee if it's defective?",
    "How long does a refund take to reach my account?",
    "Do you ship to PO boxes?",
    "Remind me: which two orders did we discuss, and what is the status of each?",
]


class CountingSummarizer:
    """Wraps the summarizer so its tokens are counted too - summaries are not free!"""

    def __init__(self):
        self.calls = self.tokens = 0

    def invoke(self, prompt):
        r = G.make_summarizer().invoke(prompt)
        self.calls += 1
        self.tokens += (r.usage_metadata or {}).get("input_tokens", 0)
        return r


def run(label: str, trigger: int) -> None:
    G.SUMMARY_TRIGGER_TOKENS = trigger
    summarizer = CountingSummarizer()
    graph = G.build_graph(summarizer=summarizer, checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": label}}
    seen: set = set()
    total = 0
    print(f"\n=== {label} ===")
    for i, text in enumerate(TURNS, start=1):
        answer = G.chat(graph, label, text, verbose=False)
        values = graph.get_state(config).values
        calls = [m for m in values["messages"] if m.type == "ai" and m.id not in seen]
        seen.update(m.id for m in calls)
        used = [(m.usage_metadata or {}).get("input_tokens", 0) for m in calls]
        total += sum(used)
        print(f"turn {i:2}  context={used[-1] if used else 0:5} tokens  model_calls={len(used)}  "
              f"stored_msgs={len(values['messages']):3}  summary={'yes' if values.get('summary') else 'no'}")
    print(f"agent input tokens: {total}   summarizer: {summarizer.calls} calls, {summarizer.tokens} tokens   "
          f"TOTAL: {total + summarizer.tokens}")
    print(f"summary: {' '.join((values.get('summary') or '-').split())[:400]}")
    print(f"last answer: {' '.join(answer.split())[:300]}")


if __name__ == "__main__":
    default_trigger = G.SUMMARY_TRIGGER_TOKENS  # read BEFORE we change it
    run("summary OFF", trigger=10**9)
    run("summary ON", trigger=default_trigger)
