"""Plain data types shared by every layer. No third-party imports."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    doc_id: str
    title: str
    section_path: str | None
    text: str
    source_url: str
    version: str | None


@dataclass(frozen=True)
class Hit:
    chunk: Chunk
    score: float


@dataclass(frozen=True)
class Source:
    number: int  # the [n] used in the answer text
    chunk: Chunk


@dataclass(frozen=True)
class Answer:
    text: str
    sources: tuple[Source, ...] = ()
    refused: bool = False
    question: str | None = None  # the standalone question that was actually answered
    notices: tuple[str, ...] = ()  # shown with the answer, e.g. personal details removed
