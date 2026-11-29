"""Retrieval pipeline (Module 6B):  vector + keyword  ->  RRF fusion  ->  rerank  ->  relevance cut-off.

Try it:  uv run python -m shoppilot.rag.retrieve "can I return a swimsuit?"
"""
import os
from functools import lru_cache

import google.auth
from google.auth.transport.requests import AuthorizedSession
from google.cloud import firestore

from shoppilot.config import get_settings
from shoppilot.logs import log
from shoppilot.rag import bm25, store

CANDIDATES = 10      # how many each retriever contributes before fusion
RRF_K = 60           # standard RRF constant: dampens the advantage of rank 1 vs rank 2
MIN_RELEVANCE = 0.2  # reranker cut-off for "relevant" - chosen from the eval (shoppilot.rag.evaluate)
RANK_URL = ("https://discoveryengine.googleapis.com/v1/projects/{project}/locations/global/"
            "rankingConfigs/default_ranking_config:rank")


def key(hit: dict) -> str:
    return f"{hit['source']}#{hit['chunk_index']}"


def rrf(*rankings: list[dict]) -> list[dict]:
    """Reciprocal Rank Fusion: score = sum of 1/(RRF_K + rank). Uses RANKS, not raw scores,
    so cosine (0..1) and BM25 (0..20+) never need to be put on the same scale."""
    scores: dict[str, float] = {}
    hits: dict[str, dict] = {}
    for ranking in rankings:
        for rank, hit in enumerate(ranking, start=1):
            scores[key(hit)] = scores.get(key(hit), 0.0) + 1 / (RRF_K + rank)
            hits.setdefault(key(hit), hit)
    return [hits[k] | {"rrf": round(scores[k], 4)} for k in sorted(scores, key=scores.get, reverse=True)]


@lru_cache
def _session() -> AuthorizedSession:
    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    return AuthorizedSession(creds)


def rerank(query: str, hits: list[dict], top_n: int) -> list[dict]:
    """Vertex AI Ranking API: a cross-encoder reads query + chunk TOGETHER -> relevance 0..1."""
    if not hits:
        return []
    project = get_settings().project_id
    r = _session().post(
        RANK_URL.format(project=project),
        headers={"x-goog-user-project": project},  # bill quota to our project (needed with user ADC)
        timeout=10,
        json={
            "model": "semantic-ranker-default@latest",
            "query": query,
            "topN": top_n,
            "records": [{"id": str(i), "title": os.path.basename(h["source"]), "content": h["text"]}
                        for i, h in enumerate(hits)],
        },
    )
    r.raise_for_status()
    return [hits[int(rec["id"])] | {"relevance": round(rec["score"], 3)} for rec in r.json()["records"]]


def search(db: firestore.Client, query: str, k: int = 3, mode: str = "rerank") -> list[dict]:
    """mode: "vector" | "hybrid" | "rerank" (the eval compares all three)."""
    vector_hits = store.search(db, query, k=CANDIDATES)
    if mode == "vector":
        return vector_hits[:k]

    fused = rrf(vector_hits, bm25.search(db, query, k=CANDIDATES))
    if mode == "hybrid":
        return fused[:k]

    try:
        ranked = rerank(query, fused, top_n=k)
    except Exception as e:  # reranker down -> degrade to hybrid instead of failing the customer
        log("WARNING", "rerank failed, falling back to hybrid", error=str(e))
        return fused[:k]
    return [h for h in ranked if h["relevance"] >= MIN_RELEVANCE]


if __name__ == "__main__":
    import sys

    db = firestore.Client(project=get_settings().project_id)
    q = " ".join(sys.argv[1:])
    for mode in ("vector", "hybrid", "rerank"):
        print(f"--- {mode}")
        for h in search(db, q, mode=mode):
            score = h.get("relevance", h.get("rrf", h.get("score")))
            print(f"  {score:<7} {os.path.basename(h['source'])}#{h['chunk_index']}  {' '.join(h['text'].split())[:70]!r}")
