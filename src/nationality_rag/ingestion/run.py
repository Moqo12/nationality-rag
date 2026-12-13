"""Week 1 ingestion: pull GOV.UK guidance pages, Home Office caseworker PDFs, and the
British Nationality Act 1981 into data/raw + data/markdown (raw files always kept, so
everything downstream can be rebuilt without re-fetching), chunk each, and store chunks -
every one carrying source_url/doc_type/version/published_date/section_path - in SQLite.

No embedding or Qdrant upsert here; that's Week 2. See cli.py for the command users
actually run.
"""

from __future__ import annotations

import json
from pathlib import Path

from rich.console import Console

from nationality_rag.config import settings
from nationality_rag.ingestion import store
from nationality_rag.ingestion.caseworker_pdf import extract_pages, page_chunks
from nationality_rag.ingestion.chunking import fixed_length_chunk, header_hierarchy_chunk
from nationality_rag.ingestion.govuk_content import (
    GovukContentClient,
    content_published_date,
    content_version,
    extract_body_html,
    extract_pdf_attachments,
)
from nationality_rag.ingestion.html_to_markdown import html_to_markdown
from nationality_rag.ingestion.legislation import LegislationClient, parse_legislation_xml

console = Console()

# GOV.UK guidance pages (document_type "answer" or "guide"), confirmed live against the
# Content API on 2026-11-29. A starting set, not exhaustive nationality-guidance coverage -
# extend this list as the eval set (Week 3) demands more source material.
GOVUK_GUIDANCE_PAGES = [
    "british-citizenship",
    "apply-citizenship-indefinite-leave-to-remain",
    "check-british-citizenship",
    "apply-citizenship-spouse",
    "apply-citizenship-british-parent",
    # Routes to settlement and the tests citizenship applicants must pass, confirmed live
    # on 2026-12-13. Settlement is a step before most citizenship applications.
    "indefinite-leave-to-remain",
    "uk-family-visa",
    "life-in-the-uk-test",
    "english-language",
]

# Home Office caseworker/policy guidance publications (document_type "guidance" with a PDF
# attachment). Confirmed live: automatic-acquisition-nationality-policy-guidance. The rest
# are listed on the same GOV.UK collection page but weren't individually re-verified here -
# ingest_caseworker_pdfs skips (with a warning) any that 404 or carry no PDF attachment.
GOVUK_CASEWORKER_PUBLICATIONS = [
    "government/publications/automatic-acquisition-nationality-policy-guidance",
    "government/publications/naturalisation-as-a-british-citizen-by-discretion-nationality-policy-guidance",
    "government/publications/children-of-british-parents-nationality-policy-guidance",
    "government/publications/renunciation-of-british-citizenship-nationality-policy-guidance",
]

# (legislation type, year, number) on legislation.gov.uk - the British Nationality Act 1981.
BNA_1981 = ("ukpga", 1981, 61)

_CHUNK_STRATEGIES = {
    "fixed_length": fixed_length_chunk,
    "header_hierarchy": header_hierarchy_chunk,
}


def ingest_all() -> None:
    with store.connect() as conn:
        ingest_govuk_guidance(conn)
        ingest_caseworker_pdfs(conn)
        ingest_legislation(conn)


def ingest_govuk_guidance(conn) -> None:
    client = GovukContentClient()
    console.print(f"[bold]GOV.UK guidance pages[/bold]: {len(GOVUK_GUIDANCE_PAGES)}")
    for base_path in GOVUK_GUIDANCE_PAGES:
        try:
            content = client.fetch_content(base_path)
        except Exception as exc:  # noqa: BLE001 - one bad page shouldn't abort the run
            console.print(f"  [yellow]skipping {base_path}: {exc}[/yellow]")
            continue

        raw_path = settings.raw_dir / "govuk" / f"{base_path.replace('/', '_')}.json"
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw_path.write_text(json.dumps(content), encoding="utf-8")

        body_html = extract_body_html(content)
        markdown_text = html_to_markdown(body_html)
        console.print(f"  {base_path}: {content.get('title')}")

        doc_id = f"govuk:{base_path}"
        source_url = f"https://www.gov.uk/{base_path}"
        version = content_version(content)
        published_date = content_published_date(content)
        _store_markdown_doc(
            conn,
            doc_id=doc_id,
            doc_type="govuk_guidance",
            title=content.get("title", base_path),
            source_url=source_url,
            version=version,
            published_date=published_date,
            markdown_text=markdown_text,
            raw_path=raw_path,
        )


def ingest_caseworker_pdfs(conn) -> None:
    client = GovukContentClient()
    console.print(
        f"[bold]Caseworker guidance publications[/bold]: {len(GOVUK_CASEWORKER_PUBLICATIONS)}"
    )
    for base_path in GOVUK_CASEWORKER_PUBLICATIONS:
        try:
            content = client.fetch_content(base_path)
        except Exception as exc:  # noqa: BLE001
            console.print(f"  [yellow]skipping {base_path}: {exc}[/yellow]")
            continue

        attachments = extract_pdf_attachments(content)
        if not attachments:
            console.print(f"  [yellow]{base_path}: no PDF attachment, skipping[/yellow]")
            continue

        version = content_version(content)
        published_date = content_published_date(content)
        for attachment in attachments:
            doc_id = f"pdf:{base_path}:{Path(attachment.url).stem}"
            raw_path = settings.raw_dir / "pdf" / Path(attachment.url).name
            raw_path.parent.mkdir(parents=True, exist_ok=True)
            client.download_pdf(attachment, raw_path)

            pages = extract_pages(raw_path)
            chunks = page_chunks(doc_id, pages)
            console.print(f"  {attachment.title}: {len(pages)} page(s)")

            store.upsert_document(
                conn,
                doc_id=doc_id,
                doc_type="caseworker_pdf",
                title=attachment.title,
                source_url=attachment.url,
                version=version,
                published_date=published_date,
                local_raw_path=str(raw_path),
                local_markdown_path=None,
            )
            store.replace_chunks(
                conn,
                doc_id=doc_id,
                strategy="page",
                chunks=chunks,
                source_url=attachment.url,
                doc_type="caseworker_pdf",
                version=version,
                published_date=published_date,
            )
            console.print(f"    stored {doc_id} (caseworker_pdf, {len(chunks)} page chunks)")


def ingest_legislation(conn) -> None:
    client = LegislationClient()
    leg_type, year, number = BNA_1981
    console.print(f"[bold]Legislation[/bold]: {leg_type}/{year}/{number}")
    xml_bytes = client.fetch_xml(leg_type, year, number)

    raw_path = settings.raw_dir / "legislation" / f"{leg_type}_{year}_{number}.xml"
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    raw_path.write_bytes(xml_bytes)

    metadata, sections = parse_legislation_xml(xml_bytes)
    console.print(f"  {metadata.title}: {len(sections)} section(s)")

    doc_id = f"legislation:{leg_type}/{year}/{number}"
    store.upsert_document(
        conn,
        doc_id=doc_id,
        doc_type="legislation",
        title=metadata.title,
        source_url=metadata.source_url,
        version=metadata.version,
        published_date=metadata.published_date,
        local_raw_path=str(raw_path),
        local_markdown_path=None,
    )

    chunks = [
        {
            "chunk_id": f"{doc_id}:section:{section.section_id}",
            "order_index": i,
            "section_path": section.citation,
            "is_table": False,
            "text": section.text,
        }
        for i, section in enumerate(sections)
        if section.text
    ]
    store.replace_chunks(
        conn,
        doc_id=doc_id,
        strategy="section",
        chunks=chunks,
        source_url=metadata.source_url,
        doc_type="legislation",
        version=metadata.version,
        published_date=metadata.published_date,
    )
    console.print(f"    stored {doc_id} ({len(chunks)} section chunks)")


def _store_markdown_doc(
    conn,
    *,
    doc_id: str,
    doc_type: str,
    title: str,
    source_url: str,
    version: str | None,
    published_date: str | None,
    markdown_text: str,
    raw_path: Path | None,
) -> None:
    markdown_path = settings.markdown_dir / f"{doc_id.replace('/', '_').replace(':', '_')}.md"
    markdown_path.parent.mkdir(parents=True, exist_ok=True)
    markdown_path.write_text(markdown_text, encoding="utf-8")

    store.upsert_document(
        conn,
        doc_id=doc_id,
        doc_type=doc_type,
        title=title,
        source_url=source_url,
        version=version,
        published_date=published_date,
        local_raw_path=str(raw_path) if raw_path else None,
        local_markdown_path=str(markdown_path),
    )
    for strategy, chunk_fn in _CHUNK_STRATEGIES.items():
        chunks = chunk_fn(doc_id, markdown_text)
        store.replace_chunks(
            conn,
            doc_id=doc_id,
            strategy=strategy,
            chunks=chunks,
            source_url=source_url,
            doc_type=doc_type,
            version=version,
            published_date=published_date,
        )
    console.print(f"    stored {doc_id} ({doc_type})")
