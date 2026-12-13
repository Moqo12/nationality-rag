from dataclasses import replace
from types import SimpleNamespace

import pytest
from qdrant_client import QdrantClient

from nationality_rag.core.domain import Chunk
from nationality_rag.indexing.pipeline import index_chunks
from nationality_rag.providers.gemini import GeminiEmbedder
from nationality_rag.providers.qdrant import QdrantStore


def _chunk(chunk_id):
    return Chunk(chunk_id, "d", "Title", None, "text", "http://x", None)


class _CountingEmbedder:
    def __init__(self, fail_after=None):
        self.embedded = []
        self.fail_after = fail_after

    def embed_documents(self, chunks):
        if self.fail_after is not None and len(self.embedded) >= self.fail_after:
            raise RuntimeError("rate limited")
        self.embedded += [c.chunk_id for c in chunks]
        return [[1.0, 0.0] for _ in chunks]


def test_index_embeds_only_new_or_changed_chunks_and_removes_stale_ones():
    store = QdrantStore(QdrantClient(":memory:"), "test", 2)
    index_chunks([_chunk("a"), _chunk("b"), _chunk("old")], _CountingEmbedder(), store)

    changed_b = replace(_chunk("b"), text="new text")
    embedder = _CountingEmbedder()
    report = index_chunks([_chunk("a"), changed_b, _chunk("c")], embedder, store)
    assert embedder.embedded == ["b", "c"]
    assert (report.embedded, report.unchanged, report.removed) == (2, 1, 1)
    assert set(store.stored_chunks()) == {"a", "b", "c"}


def test_interrupted_index_resumes_without_re_embedding():
    store = QdrantStore(QdrantClient(":memory:"), "test", 2)
    chunks = [_chunk(str(i)) for i in range(5)]
    with pytest.raises(RuntimeError):
        index_chunks(chunks, _CountingEmbedder(fail_after=2), store, batch_size=2)
    embedder = _CountingEmbedder()
    index_chunks(chunks, embedder, store, batch_size=2)
    assert embedder.embedded == ["2", "3", "4"]


def test_qdrant_store_rejects_a_different_vector_size():
    client = QdrantClient(":memory:")
    QdrantStore(client, "test", 2).upsert([_chunk("a")], [[1.0, 0.0]])
    with pytest.raises(RuntimeError, match="dimension"):
        QdrantStore(client, "test", 3).upsert([_chunk("a")], [[1.0, 0.0, 0.0]])


def test_gemini_embedder_sends_one_content_per_chunk():
    sent = []

    def embed_content(*, model, contents, config):
        sent.extend(contents)
        return SimpleNamespace(embeddings=[SimpleNamespace(values=[0.0]) for _ in contents])

    client = SimpleNamespace(models=SimpleNamespace(embed_content=embed_content))
    vectors = GeminiEmbedder(client, "m", 1).embed_documents([_chunk("a"), _chunk("b")])
    assert len(vectors) == 2
    assert sent[0].parts[0].text == "title: Title | text: text"
