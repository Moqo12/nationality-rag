"""Qdrant implementation of VectorStore."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import asdict

from qdrant_client import QdrantClient, models

from nationality_rag.core.domain import Chunk, Hit

_BATCH = 64


def _point_id(chunk_id: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, chunk_id))


class QdrantStore:
    def __init__(self, client: QdrantClient, collection: str, dimensions: int) -> None:
        self._client = client
        self._collection = collection
        self._dimensions = dimensions

    def stored_chunks(self) -> dict[str, Chunk]:
        if not self._client.collection_exists(self._collection):
            return {}
        self._check_dimensions()
        chunks: dict[str, Chunk] = {}
        offset = None
        while True:
            points, offset = self._client.scroll(
                self._collection, limit=256, offset=offset, with_payload=True, with_vectors=False
            )
            for point in points:
                chunk = Chunk(**point.payload)
                chunks[chunk.chunk_id] = chunk
            if offset is None:
                return chunks

    def upsert(self, chunks: Sequence[Chunk], vectors: Sequence[list[float]]) -> None:
        self._ensure_collection()
        points = [
            models.PointStruct(id=_point_id(c.chunk_id), vector=v, payload=asdict(c))
            for c, v in zip(chunks, vectors, strict=True)
        ]
        for start in range(0, len(points), _BATCH):
            self._client.upsert(self._collection, points=points[start : start + _BATCH])

    def keep_only(self, chunk_ids: Sequence[str]) -> int:
        if not chunk_ids:
            raise ValueError("refusing to empty the collection")
        if not self._client.collection_exists(self._collection):
            return 0
        keep = {_point_id(c) for c in chunk_ids}
        stale = [_point_id(c) for c in self.stored_chunks() if _point_id(c) not in keep]
        if stale:
            self._client.delete(self._collection, points_selector=models.PointIdsList(points=stale))
        return len(stale)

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
        else:
            self._check_dimensions()

    def _check_dimensions(self) -> None:
        size = self._client.get_collection(self._collection).config.params.vectors.size
        if size != self._dimensions:
            raise RuntimeError(
                f"collection {self._collection!r} holds {size}-dimension vectors, "
                f"but the embedder produces {self._dimensions}"
            )
