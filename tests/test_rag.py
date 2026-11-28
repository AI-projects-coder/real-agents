from unittest.mock import MagicMock

from shoppilot.rag import store


def test_should_index_versions():
    assert store.should_index(100, None)        # first version
    assert store.should_index(200, 100)         # newer version
    assert store.should_index(200, 200)         # retry of the same version
    assert not store.should_index(100, 200)     # OLD event arriving late -> ignore


def test_write_chunks_ids_and_batching(monkeypatch):
    batches = []

    def fake_embed(texts, **kw):
        batches.append(len(texts))
        return [[0.1, 0.2, 0.3] for _ in texts]

    monkeypatch.setattr(store, "embed", fake_embed)
    db = MagicMock()

    assert store.write_chunks(db, "gs://b/policies/r.md", 7, "doc1", [f"c{i}" for i in range(20)]) == 20
    assert batches == [16, 4]  # embedded in batches of EMBED_BATCH
    ids = [c.args[0] for c in db.collection.return_value.document.call_args_list]
    assert ids[0] == "doc1-0000" and ids[-1] == "doc1-0019"  # deterministic -> retries overwrite


def test_delete_stale_keeps_only_current_version():
    def chunk(gen):
        d = MagicMock()
        d.to_dict.return_value = {"generation": gen}
        return d

    db = MagicMock()
    db.collection.return_value.where.return_value.stream.return_value = [chunk(1), chunk(2), chunk(2), chunk(1)]
    assert store.delete_stale(db, "gs://b/x.md", keep_generation=2) == 2
