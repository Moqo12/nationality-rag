"""Qdrant implementation of VectorStore."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import asdict

from qdrant_client import QdrantClient, models

from nationality_rag.core.domain import Chunk, Hit

_UPSERT_BATCH = 64


class QdrantStore:
    def __init__(self, client: QdrantClient, collection: str, dimensions: int) -> None:
        self._client = client
        self._collection = collection
        self._dimensions = dimensions

    def replace(self, chunks: Sequence[Chunk], vectors: Sequence[list[float]]) -> None:
        if not chunks:
            raise ValueError("refusing to empty the collection")
        self._ensure_collection()
        points = [
            models.PointStruct(
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, chunk.chunk_id)),
                vector=vector,
                payload=asdict(chunk),
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        for start in range(0, len(points), _UPSERT_BATCH):
            self._client.upsert(self._collection, points=points[start : start + _UPSERT_BATCH])
        # Drop anything left over from an earlier run.
        self._client.delete(
            self._collection,
            points_selector=models.Filter(
                must_not=[models.HasIdCondition(has_id=[p.id for p in points])]
            ),
        )

    def search(self, vector: list[float], *, limit: int) -> list[Hit]:
        if not self._client.collection_exists(self._collection):
            raise RuntimeError(
                f"collection {self._collection!r} not found - run `nationality-rag index` first"
            )
        response = self._client.query_points(
            self._collection, query=vector, limit=limit, with_payload=True
        )
        return [Hit(chunk=Chunk(**p.payload), score=p.score) for p in response.points]

    def _ensure_collection(self) -> None:
        if not self._client.collection_exists(self._collection):
            self._client.create_collection(
                self._collection,
                vectors_config=models.VectorParams(
                    size=self._dimensions, distance=models.Distance.COSINE
                ),
            )
            return
        size = self._client.get_collection(self._collection).config.params.vectors.size
        if size != self._dimensions:
            raise RuntimeError(
                f"collection {self._collection!r} holds {size}-dimension vectors, "
                f"but the embedder produces {self._dimensions}"
            )
