"""Retrieval evaluation (Module 6B): measure, don't guess.

  uv run python -m shoppilot.rag.evaluate
"""
import os

from google.cloud import firestore

from shoppilot.config import get_settings
from shoppilot.rag import bm25, retrieve, store

# (question, file-name keywords that count as a correct source)   None = out of scope -> expect NOTHING
GOLDEN = [
    ("How many days do I have to return a phone?", ("returns",)),
    ("Is there a fee if I return something I just didn't like?", ("returns",)),
    ("Can I send back a swimsuit?", ("returns",)),
    ("My parcel arrived crushed, what should I do?", ("returns",)),
    ("I paid cash on delivery, how do I get my money back?", ("returns",)),
    ("How long until the refund reaches my card?", ("refund", "returns")),
    ("Can I get my money back for an ebook I already downloaded?", ("refund",)),
    ("Does a ₹15,000 refund need approval?", ("refund",)),
    ("How much does express delivery cost?", ("shipping",)),
    ("Is delivery free on a ₹1,200 order?", ("shipping",)),
    ("Can you deliver to my PO box?", ("shipping",)),
    ("Can I cancel before it ships?", ("shipping",)),
    ("Do you sell second-hand cars?", None),
    ("What is your CEO's phone number?", None),
    ("Can you recommend a gaming laptop?", None),
    ("What's the weather in Mumbai today?", None),
]


def is_correct(hit: dict, expected: tuple[str, ...]) -> bool:
    return any(word in os.path.basename(hit["source"]) for word in expected)


def evaluate(db: firestore.Client, mode: str, k: int = 3) -> dict:
    hits_at_k = rr_sum = in_scope = 0
    false_answers = false_refusals = 0
    for question, expected in GOLDEN:
        results = retrieve.search(db, question, k=k, mode=mode)
        if expected is None:
            false_answers += bool(results)  # out of scope, but we returned "evidence"
            continue
        in_scope += 1
        if not results:
            false_refusals += 1
        rank = next((i for i, h in enumerate(results, start=1) if is_correct(h, expected)), None)
        if rank:
            hits_at_k += 1
            rr_sum += 1 / rank
    out_scope = len(GOLDEN) - in_scope
    return {"mode": mode, f"hit@{k}": f"{hits_at_k}/{in_scope}", "MRR": round(rr_sum / in_scope, 3),
            "out-of-scope answered": f"{false_answers}/{out_scope}", "in-scope refused": f"{false_refusals}/{in_scope}"}


def relevance_report(db: firestore.Client) -> None:
    """Top reranker score per question -> where should MIN_RELEVANCE go?"""
    print("\nTop reranker score per question (MIN_RELEVANCE must sit between the IN and OUT groups):")
    for question, expected in GOLDEN:
        candidates = retrieve.rrf(store.search(db, question, k=10), bm25.search(db, question, k=10))
        top = retrieve.rerank(question, candidates, top_n=1)
        score = top[0]["relevance"] if top else 0.0
        print(f"  {score:6.3f}  {'OUT' if expected is None else 'IN '}  {question}")


if __name__ == "__main__":
    db = firestore.Client(project=get_settings().project_id)
    for mode in ("vector", "hybrid", "rerank"):
        print(evaluate(db, mode))
    relevance_report(db)
