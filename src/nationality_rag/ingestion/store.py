"""Thin SQLite access layer. Schema lives in schema.sql, applied idempotently."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from importlib import resources
from pathlib import Path

from nationality_rag.config import settings


def _schema_sql() -> str:
    return resources.files("nationality_rag.ingestion").joinpath("schema.sql").read_text()


@contextmanager
def connect(db_path: Path | None = None):
    path = db_path or settings.sqlite_path
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(_schema_sql())
        yield conn
        conn.commit()
    finally:
        conn.close()


def upsert_document(
    conn: sqlite3.Connection,
    *,
    doc_id: str,
    doc_type: str,
    title: str,
    source_url: str,
    version: str | None = None,
    published_date: str | None = None,
    local_raw_path: str | None = None,
    local_markdown_path: str | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO documents (
            doc_id, doc_type, title, source_url, version, published_date,
            local_raw_path, local_markdown_path, downloaded_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (doc_id) DO UPDATE SET
            doc_type = excluded.doc_type,
            title = excluded.title,
            source_url = excluded.source_url,
            version = excluded.version,
            published_date = excluded.published_date,
            local_raw_path = COALESCE(excluded.local_raw_path, documents.local_raw_path),
            local_markdown_path = COALESCE(excluded.local_markdown_path, documents.local_markdown_path),
            downloaded_at = excluded.downloaded_at
        """,
        (
            doc_id,
            doc_type,
            title,
            source_url,
            version,
            published_date,
            local_raw_path,
            local_markdown_path,
            datetime.now(UTC).isoformat(),
        ),
    )


def replace_chunks(
    conn: sqlite3.Connection,
    *,
    doc_id: str,
    strategy: str,
    chunks: list[dict],
    source_url: str,
    doc_type: str,
    version: str | None,
    published_date: str | None,
) -> None:
    """Replace all chunks for this (doc, strategy) pair - ingestion is idempotent per run."""
    conn.execute(
        "DELETE FROM chunks WHERE doc_id = ? AND strategy = ?",
        (doc_id, strategy),
    )
    conn.executemany(
        """
        INSERT INTO chunks (
            chunk_id, doc_id, strategy, order_index, section_path, is_table, text,
            source_url, doc_type, version, published_date
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                c["chunk_id"],
                doc_id,
                strategy,
                c["order_index"],
                c.get("section_path"),
                int(c.get("is_table", False)),
                c["text"],
                source_url,
                doc_type,
                version,
                published_date,
            )
            for c in chunks
        ],
    )


def record_eval_result(
    conn: sqlite3.Connection,
    *,
    run_id: str,
    question_id: str,
    metric_name: str,
    metric_value: float,
) -> None:
    conn.execute(
        """
        INSERT INTO eval_results (run_id, question_id, metric_name, metric_value, recorded_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (run_id, question_id, metric_name, metric_value, datetime.now(UTC).isoformat()),
    )
