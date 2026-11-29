"""Caseworker PDF text extraction.

pypdf gives plain per-page text with no font/heading metadata (unlike the HTML path,
there's no reliable way to detect "this line is a heading" from a PDF's extracted text
alone without layout analysis), so Week 1 chunks these page-by-page: one chunk per page,
`section_path` set to "Page N of M". This is a coarser grain than the markdown
header-hierarchy chunking used for GOV.UK/legislation text, and is expected to be
revisited once chunking strategy itself becomes an eval variable (Week 4).
"""

from __future__ import annotations

from pathlib import Path

from pypdf import PdfReader


def extract_pages(pdf_path: Path) -> list[str]:
    reader = PdfReader(str(pdf_path))
    return [(page.extract_text() or "").strip() for page in reader.pages]


def page_chunks(doc_id: str, pages: list[str]) -> list[dict]:
    total = len(pages)
    chunks = []
    order_index = 0
    for i, text in enumerate(pages):
        if not text:
            continue
        chunks.append(
            {
                "chunk_id": f"{doc_id}:page:{order_index:04d}",
                "order_index": order_index,
                "section_path": f"Page {i + 1} of {total}",
                "is_table": False,
                "text": text,
            }
        )
        order_index += 1
    return chunks
