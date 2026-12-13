"""The interfaces the rest of the app depends on. To swap a model or database, write a
class with these methods under providers/ and pick it in wiring.py.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Protocol

from nationality_rag.core.domain import Chunk, Hit


class Embedder(Protocol):
    def embed_documents(self, chunks: Sequence[Chunk]) -> list[list[float]]:
        """One vector per chunk, in order."""
        ...

    def embed_query(self, question: str) -> list[float]: ...


class LLM(Protocol):
    def generate(self, *, system: str, prompt: str) -> str: ...

    def stream(self, *, system: str, prompt: str) -> Iterator[str]:
        """The reply in pieces, as the model produces them."""
        ...


class VectorStore(Protocol):
    def stored_chunks(self) -> dict[str, Chunk]:
        """Every chunk in the store, by chunk_id. Empty if the store doesn't exist yet."""
        ...

    def upsert(self, chunks: Sequence[Chunk], vectors: Sequence[list[float]]) -> None: ...

    def keep_only(self, chunk_ids: Sequence[str]) -> int:
        """Delete every chunk not listed; return how many were deleted."""
        ...

    def search(self, vector: list[float], *, limit: int) -> list[Hit]: ...
