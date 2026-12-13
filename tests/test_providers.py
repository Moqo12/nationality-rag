from types import SimpleNamespace

import pytest
from qdrant_client import QdrantClient

from nationality_rag.core.domain import Chunk
from nationality_rag.providers.gemini import GeminiEmbedder
from nationality_rag.providers.qdrant import QdrantStore


def _chunk(chunk_id):
    return Chunk(chunk_id, "d", "Title", None, "text", "http://x", None)


def test_qdrant_store_replaces_stale_chunks():
    store = QdrantStore(QdrantClient(":memory:"), "test", 2)
    store.replace([_chunk("old"), _chunk("kept")], [[1.0, 0.0], [0.0, 1.0]])
    store.replace([_chunk("kept")], [[0.0, 1.0]])
    assert [h.chunk for h in store.search([1.0, 0.0], limit=5)] == [_chunk("kept")]


def test_qdrant_store_rejects_a_different_vector_size():
    client = QdrantClient(":memory:")
    QdrantStore(client, "test", 2).replace([_chunk("a")], [[1.0, 0.0]])
    with pytest.raises(RuntimeError, match="dimension"):
        QdrantStore(client, "test", 3).replace([_chunk("a")], [[1.0, 0.0, 0.0]])


def test_gemini_embedder_sends_one_content_per_chunk():
    sent = []

    def embed_content(*, model, contents, config):
        sent.extend(contents)
        return SimpleNamespace(embeddings=[SimpleNamespace(values=[0.0]) for _ in contents])

    client = SimpleNamespace(models=SimpleNamespace(embed_content=embed_content))
    vectors = GeminiEmbedder(client, "m", 1).embed_documents([_chunk("a"), _chunk("b")])
    assert len(vectors) == 2
    assert sent[0].parts[0].text == "title: Title | text: text"
