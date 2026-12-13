"""Reads ingested chunks back out of storage. The only reader that knows it is SQLite."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from contextlib import closing
from pathlib import Path

from nationality_rag.core.domain import Chunk

# One strategy per source type, so GOV.UK pages, PDFs and the Act are all covered.
MAIN_STRATEGIES = ("header_hierarchy", "page", "section")


def load_chunks(db_path: Path, strategies: Sequence[str] = MAIN_STRATEGIES) -> list[Chunk]:
    if not db_path.exists():
        raise FileNotFoundError(f"{db_path} not found - run `nationality-rag ingest` first")
    placeholders = ", ".join("?" * len(strategies))
    with closing(sqlite3.connect(db_path)) as conn:
        rows = conn.execute(
            "SELECT c.chunk_id, c.doc_id, d.title, c.section_path, c.text, c.source_url, "
            "c.version FROM chunks c JOIN documents d ON d.doc_id = c.doc_id "
            f"WHERE c.strategy IN ({placeholders}) ORDER BY c.doc_id, c.order_index",
            tuple(strategies),
        ).fetchall()
    return [Chunk(*row) for row in rows]
