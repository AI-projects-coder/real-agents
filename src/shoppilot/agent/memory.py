"""Long-term memory (Module 7B): facts about a CUSTOMER that outlive any single conversation.

  customers/{customer_id}/memories/{fact_id}   ->  {"fact": "...", "saved_at": ...}
"""
import datetime as dt
import hashlib
from functools import lru_cache

from google.cloud import firestore

from shoppilot.config import get_settings

MAX_FACTS = 20         # only the newest facts go into the prompt (memory has a token cost too)
MAX_FACT_CHARS = 200


@lru_cache
def _db() -> firestore.Client:
    return firestore.Client(project=get_settings().project_id)


def _facts(customer_id: str):
    return _db().collection("customers").document(customer_id).collection("memories")


def save(customer_id: str, fact: str) -> dict:
    fact = " ".join(fact.split())[:MAX_FACT_CHARS]
    fact_id = hashlib.sha256(fact.lower().encode()).hexdigest()[:16]  # same fact twice = one document
    _facts(customer_id).document(fact_id).set({"fact": fact, "saved_at": dt.datetime.now(dt.UTC)})
    return {"saved": True, "fact": fact}


def load(customer_id: str) -> list[str]:
    docs = (_facts(customer_id).order_by("saved_at", direction=firestore.Query.DESCENDING)
            .limit(MAX_FACTS).stream())
    return [d.get("fact") for d in docs]


def forget_all(customer_id: str) -> int:
    """Right to erasure: a customer can ask us to delete everything we remember."""
    docs = list(_facts(customer_id).stream())
    for d in docs:
        d.reference.delete()
    return len(docs)
