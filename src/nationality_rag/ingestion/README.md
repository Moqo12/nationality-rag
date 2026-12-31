# ingestion

Fetches the law and guidance, splits it into chunks and stores them in SQLite. Runs with
`uv run nationality-rag ingest`.

## How it works

Solid arrows are calls and dashed arrows are replies.

```mermaid
sequenceDiagram
    participant R as run.py
    participant G as govuk_content.py
    participant H as html_to_markdown.py
    participant C as chunking.py
    participant P as caseworker_pdf.py
    participant L as legislation.py
    participant S as store.py
    loop Each GOV.UK page
        R->>G: fetch_content()
        G-->>R: page as JSON
        R->>R: save raw copy
        R->>H: html_to_markdown()
        H-->>R: Markdown, tables kept
        R->>S: upsert_document()
        R->>C: split by heading, and by length
        C-->>R: chunks
        R->>S: replace_chunks()
    end
    loop Each caseworker publication
        R->>G: fetch_content()
        G-->>R: PDF links
        R->>G: download_pdf()
        R->>P: extract_pages(), page_chunks()
        P-->>R: one chunk per page
        R->>S: upsert_document(), replace_chunks()
    end
    R->>L: fetch_xml() for the 1981 Act
    L-->>R: XML
    R->>R: save raw copy
    R->>L: parse_legislation_xml()
    L-->>R: sections and Schedule paragraphs
    R->>S: upsert_document(), replace_chunks()
```

## Files

| File | What it does |
|---|---|
| `run.py` | Lists the sources and runs each one through its path |
| `govuk_content.py` | Fetches GOV.UK pages and PDFs |
| `html_to_markdown.py` | Converts pages to Markdown, keeping tables |
| `chunking.py` | Splits Markdown by heading or by length |
| `caseworker_pdf.py` | Reads PDF text, one chunk per page |
| `legislation.py` | Fetches and reads the British Nationality Act 1981 |
| `store.py`, `schema.sql` | The SQLite tables and how they are written |

## Good to know

- To add a GOV.UK page or publication, add it to the lists at the top of `run.py`.
- A page or publication that can't be fetched, or has no PDF, is skipped and the run continues.
- GOV.UK pages are chunked two ways. Only the chunks split by heading are indexed; the ones
  split by length are not.
- No key is needed, but set `NATIONALITY_RAG_HTTP_USER_AGENT` so the sites can identify you.

[Back to the main README](../../../README.md)
