"""Command-line entry point: `nationality-rag <command>` (see pyproject.toml [project.scripts])."""

import typer
from rich.console import Console

app = typer.Typer()
console = Console()


@app.command()
def ingest() -> None:
    """Pull GOV.UK guidance pages, caseworker PDFs, and the BNA 1981 into data/, chunk
    them, and store the chunks in SQLite. Everything here is a free API - no cost, no key.
    """
    from nationality_rag.ingestion.run import ingest_all

    ingest_all()


@app.command()
def index() -> None:
    """Embed the ingested chunks and load them into Qdrant. Calls the Gemini API."""
    from nationality_rag import wiring
    from nationality_rag.config import settings
    from nationality_rag.corpus import load_chunks
    from nationality_rag.indexing import index_chunks

    count = index_chunks(
        load_chunks(settings.sqlite_path),
        wiring.build_embedder(),
        wiring.build_vector_store(),
        on_progress=lambda done, total: console.print(f"  embedded {done}/{total}"),
    )
    console.print(f"Indexed {count} chunks.")


@app.command()
def ask(question: str) -> None:
    """Answer a question from the indexed sources, with citations."""
    from nationality_rag import wiring

    answer = wiring.build_agent().ask(question)
    console.print(answer.text, markup=False)
    for source in answer.sources:
        chunk = source.chunk
        console.print(
            f"\n[{source.number}] {chunk.title} - {chunk.section_path or 'whole document'}"
            f"\n    {chunk.source_url} (version {chunk.version or 'unknown'})",
            markup=False,
        )
    console.print("\nNot legal advice.")


if __name__ == "__main__":
    app()
