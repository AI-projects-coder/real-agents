"""Vector store for RAG (Module 6A): chunks + embeddings in Firestore, LATEST version of each file only.

  sources/{source_id}     -> which generation of each file is current (the version guard)
  chunks/{doc_id}-{i}     -> one doc per chunk: text + embedding + metadata

Try it:  uv run python -m shoppilot.rag.store "how long can I return a phone?"
"""
import datetime as dt
import hashlib
import os

from google.cloud import firestore
from google.cloud.firestore_v1 import FieldFilter
from google.cloud.firestore_v1.base_vector_query import DistanceMeasure
from google.cloud.firestore_v1.vector import Vector

from shoppilot.llm import embed

CHUNKS = "chunks"
SOURCES = "sources"
EMBED_BATCH = 16   # texts per embedding request
WRITE_BATCH = 400  # Firestore allows max 500 writes per batch
DIMS = 768         # MUST match the vector index dimension in infra/firestore.tf


def source_id(source: str) -> str:
    """Stable id for a FILE across all its versions (doc_id from Module 4 = ONE version)."""
    return hashlib.sha256(source.encode()).hexdigest()[:24]


def should_index(new_generation: int, current_generation: int | None) -> bool:
    """Index if nothing is indexed yet, or this is the same (retry) or a newer version."""
    return current_generation is None or new_generation >= current_generation


def current_generation(db: firestore.Client, source: str) -> int | None:
    snap = db.collection(SOURCES).document(source_id(source)).get()
    return snap.to_dict()["generation"] if snap.exists else None


def claim_latest(db: firestore.Client, source: str, generation: int, doc_id: str) -> bool:
    """Atomically mark this version as current, UNLESS a newer one already won (out-of-order events)."""
    ref = db.collection(SOURCES).document(source_id(source))

    @firestore.transactional
    def _claim(tx) -> bool:
        snap = ref.get(transaction=tx)
        current = snap.to_dict()["generation"] if snap.exists else None
        if not should_index(generation, current):
            return False
        tx.set(ref, {"source": source, "generation": generation, "doc_id": doc_id,
                     "updated_at": dt.datetime.now(dt.UTC)})
        return True

    return _claim(db.transaction())


def write_chunks(db: firestore.Client, source: str, generation: int, doc_id: str, chunks: list[str]) -> int:
    """Embed + store every chunk. Deterministic ids -> a retry overwrites instead of duplicating."""
    title = os.path.basename(source)
    vectors: list[list[float]] = []
    for i in range(0, len(chunks), EMBED_BATCH):
        batch = chunks[i : i + EMBED_BATCH]
        # embed WITH the file name: "15 days" means more when the model knows it's from returns-policy.md
        vectors += embed([f"Document: {title}\n\n{c}" for c in batch], task_type="RETRIEVAL_DOCUMENT", dims=DIMS)

    now = dt.datetime.now(dt.UTC)
    for start in range(0, len(chunks), WRITE_BATCH):
        wb = db.batch()
        for i in range(start, min(start + WRITE_BATCH, len(chunks))):
            wb.set(db.collection(CHUNKS).document(f"{doc_id}-{i:04d}"), {
                "source": source, "source_id": source_id(source), "generation": generation,
                "doc_id": doc_id, "chunk_index": i, "text": chunks[i],
                "embedding": Vector(vectors[i]), "indexed_at": now,
            })
        wb.commit()
    return len(chunks)


def delete_stale(db: firestore.Client, source: str, keep_generation: int | None) -> int:
    """Delete this file's chunks from every version except keep_generation."""
    docs = db.collection(CHUNKS).where(filter=FieldFilter("source_id", "==", source_id(source))).stream()
    stale = [d.reference for d in docs if d.to_dict().get("generation") != keep_generation]
    for start in range(0, len(stale), WRITE_BATCH):
        wb = db.batch()
        for ref in stale[start : start + WRITE_BATCH]:
            wb.delete(ref)
        wb.commit()
    return len(stale)


def search(db: firestore.Client, query: str, k: int = 5) -> list[dict]:
    """Nearest chunks to the query (cosine). Score = 1 - distance, higher is better."""
    q = embed([query], task_type="RETRIEVAL_QUERY", dims=DIMS)[0]
    hits = db.collection(CHUNKS).find_nearest(
        vector_field="embedding", query_vector=Vector(q), distance_measure=DistanceMeasure.COSINE,
        limit=k, distance_result_field="distance",
    ).get()
    return [{"score": round(1 - d.get("distance"), 3), "source": d.get("source"),
             "chunk_index": d.get("chunk_index"), "text": d.get("text")} for d in hits]


if __name__ == "__main__":
    import sys

    from shoppilot.config import get_settings

    db = firestore.Client(project=get_settings().project_id)
    for h in search(db, " ".join(sys.argv[1:]), k=5):
        print(f"{h['score']:.3f}  {h['source']}#{h['chunk_index']}  {h['text'][:90]!r}")
