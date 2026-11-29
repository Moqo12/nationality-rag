"""Two chunking strategies, ported from proxy-rag:

- `fixed_length_chunk`: naive fixed character limit, no structure/metadata.
- `header_hierarchy_chunk`: splits on markdown headers (# / ## / ###) first, tracking a
  breadcrumb `section_path`, then sub-splits any section still too large.

Both strategies produce dicts with stable, deterministic chunk_ids of the form
"{doc_id}:{strategy}:{order_index:04d}" - stable across re-runs of the same input, not
across edits to the source document (ingestion replaces chunks wholesale, see
ingestion.store.replace_chunks).
"""

from __future__ import annotations

import re

_HEADER_RE = re.compile(r"^(#{1,6})\s+(.*)$")
_TABLE_MARKER = "| --- |"


def _chunk_id(doc_id: str, strategy: str, order_index: int) -> str:
    return f"{doc_id}:{strategy}:{order_index:04d}"


def fixed_length_chunk(
    doc_id: str,
    markdown_text: str,
    *,
    chunk_size: int = 1000,
    overlap: int = 100,
) -> list[dict]:
    chunks: list[dict] = []
    start = 0
    order_index = 0
    text_len = len(markdown_text)
    while start < text_len:
        end = min(start + chunk_size, text_len)
        text = markdown_text[start:end].strip()
        if text:
            chunks.append(
                {
                    "chunk_id": _chunk_id(doc_id, "fixed_length", order_index),
                    "order_index": order_index,
                    "section_path": None,
                    "is_table": _TABLE_MARKER in text,
                    "text": text,
                }
            )
            order_index += 1
        if end == text_len:
            break
        start = end - overlap
    return chunks


def header_hierarchy_chunk(
    doc_id: str,
    markdown_text: str,
    *,
    max_section_chars: int = 2000,
    overlap: int = 100,
) -> list[dict]:
    sections = _split_by_headers(markdown_text)
    chunks: list[dict] = []
    order_index = 0
    for section_path, text in sections:
        text = text.strip()
        if not text:
            continue
        pieces = (
            [text]
            if len(text) <= max_section_chars
            else _split_with_overlap(text, max_section_chars, overlap)
        )
        for piece in pieces:
            chunks.append(
                {
                    "chunk_id": _chunk_id(doc_id, "header_hierarchy", order_index),
                    "order_index": order_index,
                    "section_path": section_path,
                    "is_table": _TABLE_MARKER in piece,
                    "text": piece,
                }
            )
            order_index += 1
    return chunks


def _split_by_headers(markdown_text: str) -> list[tuple[str | None, str]]:
    """Walk the document line by line, tracking a header stack (by level) to build each
    section's breadcrumb, e.g. "Eligibility > Good character requirement".
    """
    sections: list[tuple[str | None, str]] = []
    stack: list[tuple[int, str]] = []  # (level, title)
    current_lines: list[str] = []

    def flush() -> None:
        path = " > ".join(title for _, title in stack) or None
        sections.append((path, "\n".join(current_lines)))
        current_lines.clear()

    for line in markdown_text.splitlines():
        match = _HEADER_RE.match(line)
        if match:
            flush()
            level = len(match.group(1))
            title = match.group(2).strip()
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, title))
        else:
            current_lines.append(line)
    flush()
    return [s for s in sections if s[1].strip()]


def _split_with_overlap(text: str, size: int, overlap: int) -> list[str]:
    pieces = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        pieces.append(text[start:end])
        if end == len(text):
            break
        start = end - overlap
    return pieces
