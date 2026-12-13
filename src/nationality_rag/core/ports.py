"""The interfaces the rest of the app depends on. To swap a model or database, write a
class with these methods under providers/ and pick it in wiring.py.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from nationality_rag.core.domain import Chunk, Hit


class Embedder(Protocol):
    def embed_documents(self, chunks: Sequence[Chunk]) -> list[list[float]]:
        """One vector per chunk, in order."""
        ...

    def embed_query(self, question: str) -> list[float]: ...


class LLM(Protocol):
    def generate(self, *, system: str, prompt: str) -> str: ...


class VectorStore(Protocol):
    def replace(self, chunks: Sequence[Chunk], vectors: Sequence[list[float]]) -> None:
        """Make the store hold exactly these chunks."""
        ...

    def search(self, vector: list[float], *, limit: int) -> list[Hit]: ...
