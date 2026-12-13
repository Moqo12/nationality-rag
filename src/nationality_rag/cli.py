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
    from nationality_rag.indexing.corpus import load_chunks
    from nationality_rag.indexing.pipeline import index_chunks

    report = index_chunks(
        load_chunks(settings.sqlite_path),
        wiring.build_embedder(),
        wiring.build_vector_store(),
        on_progress=lambda done, total: console.print(f"  embedded {done}/{total}"),
    )
    console.print(
        f"Embedded {report.embedded} new or changed chunks; {report.unchanged} unchanged, "
        f"{report.removed} removed."
    )


@app.command()
def ask(question: str) -> None:
    """Answer a question from the indexed sources, with citations."""
    from nationality_rag import wiring

    _print_answer(wiring.build_agent().ask(question))


@app.command()
def chat() -> None:
    """Ask questions in a conversation, so follow-ups work. Type "exit" to leave."""
    import uuid

    from nationality_rag import wiring

    agent = wiring.build_agent()
    conversation_id = str(uuid.uuid4())
    console.print('Ask a question, then follow up. Type "exit" to leave.')
    while True:
        try:
            question = console.input("\n> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if question.lower() in ("exit", "quit"):
            break
        if not question:
            continue
        try:
            answer = agent.ask(question, conversation_id=conversation_id)
        except Exception as exc:  # noqa: BLE001 - e.g. a rate limit; keep the conversation
            console.print(f"Could not answer: {exc}", markup=False)
            continue
        if answer.question != question:
            console.print(f"(read as: {answer.question})", style="dim", markup=False)
        _print_answer(answer)


def _print_answer(answer) -> None:
    console.print(answer.text, markup=False)
    for source in answer.sources:
        chunk = source.chunk
        console.print(
            f"\n[{source.number}] {chunk.title} - {chunk.section_path or 'whole document'}"
            f"\n    {chunk.source_url} (version {chunk.version or 'unknown'})",
            markup=False,
        )
    for notice in answer.notices:
        console.print(f"\n{notice}", style="dim", markup=False)
    console.print("\nNot legal advice.")


if __name__ == "__main__":
    app()
