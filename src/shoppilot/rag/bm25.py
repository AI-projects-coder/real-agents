"""Keyword search (BM25) over all chunks, in memory (Module 6B).

Fine for thousands of chunks. At scale: Postgres full-text, Elasticsearch/OpenSearch or Vertex AI Search.
"""
import math
import re
import time
from collections import Counter

from google.cloud import firestore

from shoppilot.rag import store

TOKEN = re.compile(r"₹?\d[\d,]*|\w+")  # keeps "₹99" and "10,000" as single tokens
STOPWORDS = {"a", "an", "the", "is", "are", "do", "does", "i", "my", "you", "your", "to", "of", "for",
             "in", "on", "and", "or", "it", "can", "what", "how", "if", "be", "me", "we", "with", "there"}
CACHE_SECONDS = 300
_cache: dict = {"at": 0.0, "chunks": []}


def tokenize(text: str) -> list[str]:
    return [t.replace(",", "") for t in TOKEN.findall(text.lower()) if t not in STOPWORDS]


def bm25_scores(query: list[str], docs: list[list[str]], k1: float = 1.5, b: float = 0.75) -> list[float]:
    """Classic BM25: rare words count more (idf), repeats help but saturate (k1), long docs are penalised (b)."""
    n = len(docs)
    avgdl = sum(map(len, docs)) / n if n else 0.0
    df = Counter(t for d in docs for t in set(d))
    scores = []
    for d in docs:
        tf = Counter(d)
        s = 0.0
        for t in query:
            if t in tf:
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                s += idf * tf[t] * (k1 + 1) / (tf[t] + k1 * (1 - b + b * len(d) / avgdl))
        scores.append(s)
    return scores


def _all_chunks(db: firestore.Client) -> list[dict]:
    """All chunk texts, cached for CACHE_SECONDS (new policies appear within 5 minutes)."""
    if time.time() - _cache["at"] > CACHE_SECONDS:
        docs = db.collection(store.CHUNKS).select(["source", "chunk_index", "text"]).stream()
        _cache["chunks"] = [{"source": d.get("source"), "chunk_index": d.get("chunk_index"), "text": d.get("text")}
                            for d in docs]
        _cache["at"] = time.time()
    return _cache["chunks"]


def search(db: firestore.Client, query: str, k: int = 10) -> list[dict]:
    chunks = _all_chunks(db)
    scores = bm25_scores(tokenize(query), [tokenize(c["text"]) for c in chunks])
    ranked = sorted(zip(scores, chunks), key=lambda x: x[0], reverse=True)
    return [{**c, "bm25": round(s, 3)} for s, c in ranked[:k] if s > 0]  # no shared words = not a match
