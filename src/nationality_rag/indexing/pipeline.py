"""Embed chunks and load them into a vector store."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from nationality_rag.core.domain import Chunk
from nationality_rag.core.ports import Embedder, VectorStore


def index_chunks(
    chunks: Sequence[Chunk],
    embedder: Embedder,
    store: VectorStore,
    *,
    batch_size: int = 20,
    on_progress: Callable[[int, int], None] | None = None,
) -> int:
    if not chunks:
        raise ValueError("no chunks to index")
    vectors: list[list[float]] = []
    for start in range(0, len(chunks), batch_size):
        vectors.extend(embedder.embed_documents(chunks[start : start + batch_size]))
        if on_progress:
            on_progress(len(vectors), len(chunks))
    # Written only once everything has embedded, so a failure leaves the store untouched.
    store.replace(chunks, vectors)
    return len(chunks)
