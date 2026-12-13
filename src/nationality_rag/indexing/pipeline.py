"""Embed chunks and load them into a vector store, embedding only what is new or changed.

Each batch is saved as soon as it is embedded, so an interrupted run (e.g. at a rate limit)
picks up where it stopped. Changing the embedding model needs a new collection name, since
stored chunks are compared by content only.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from nationality_rag.core.domain import Chunk
from nationality_rag.core.ports import Embedder, VectorStore


@dataclass(frozen=True)
class IndexReport:
    embedded: int
    unchanged: int
    removed: int


def index_chunks(
    chunks: Sequence[Chunk],
    embedder: Embedder,
    store: VectorStore,
    *,
    batch_size: int = 20,
    on_progress: Callable[[int, int], None] | None = None,
) -> IndexReport:
    if not chunks:
        raise ValueError("no chunks to index")
    stored = store.stored_chunks()
    todo = [c for c in chunks if stored.get(c.chunk_id) != c]
    for start in range(0, len(todo), batch_size):
        batch = todo[start : start + batch_size]
        store.upsert(batch, embedder.embed_documents(batch))
        if on_progress:
            on_progress(start + len(batch), len(todo))
    removed = store.keep_only([c.chunk_id for c in chunks])
    return IndexReport(embedded=len(todo), unchanged=len(chunks) - len(todo), removed=removed)
