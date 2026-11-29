"""Command-line entry point: `nationality-rag <command>` (see pyproject.toml [project.scripts])."""

from __future__ import annotations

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


if __name__ == "__main__":
    app()
