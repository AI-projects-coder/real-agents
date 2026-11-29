from shoppilot.rag import bm25, retrieve


def test_tokenize_keeps_money_and_numbers():
    assert bm25.tokenize("A fee of ₹99 for 10,000 items") == ["fee", "₹99", "10000", "items"]


def test_bm25_prefers_matching_rare_words():
    docs = [bm25.tokenize(t) for t in ["shipping costs ₹199", "returns cost ₹99 fee", "refunds take 5 days"]]
    scores = bm25.bm25_scores(bm25.tokenize("₹99 fee"), docs)
    assert scores.index(max(scores)) == 1
    assert scores[2] == 0  # no shared words


def test_rrf_rewards_agreement():
    a = [{"source": "x", "chunk_index": 0}, {"source": "y", "chunk_index": 0}]
    b = [{"source": "y", "chunk_index": 0}, {"source": "z", "chunk_index": 0}]
    assert retrieve.key(retrieve.rrf(a, b)[0]) == "y#0"  # in BOTH lists beats #1 in only one


def test_cutoff_and_fallback(monkeypatch):
    hit = {"source": "gs://b/policies/returns.md", "chunk_index": 0, "text": "t"}
    monkeypatch.setattr(retrieve.store, "search", lambda db, q, k: [hit])
    monkeypatch.setattr(retrieve.bm25, "search", lambda db, q, k: [])

    # irrelevant -> below MIN_RELEVANCE -> nothing ("I don't know")
    monkeypatch.setattr(retrieve, "rerank", lambda q, hits, top_n: [hits[0] | {"relevance": 0.05}])
    assert retrieve.search(None, "second-hand cars?") == []

    # reranker down -> degrade to hybrid, still answer
    def boom(*a, **kw):
        raise RuntimeError("ranking API down")
    monkeypatch.setattr(retrieve, "rerank", boom)
    assert len(retrieve.search(None, "returns?")) == 1
