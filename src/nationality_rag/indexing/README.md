# indexing

Embeds the stored chunks and loads them into Qdrant, so questions can be matched to them. Runs
with `uv run nationality-rag index`, after `ingest`.

## How it works

Solid arrows are calls and dashed arrows are replies.

```mermaid
sequenceDiagram
    participant I as cli.py
    participant C as corpus.py
    participant D as SQLite
    participant P as pipeline.py
    participant G as Gemini
    participant Q as Qdrant
    I->>C: load_chunks()
    C->>D: read chunks and titles
    D-->>C: rows
    C-->>I: chunks
    I->>P: index_chunks()
    P->>Q: stored_chunks()
    Q-->>P: what is there now
    P->>P: find new or changed chunks
    loop Each batch of 20
        P->>G: embed_documents()
        G-->>P: vectors
        P->>Q: upsert()
    end
    P->>Q: keep_only(), delete the rest
    P-->>I: counts of embedded, unchanged and removed
```

## Files

| File | What it does |
|---|---|
| `corpus.py` | Reads chunks from SQLite. It chooses which chunk types are indexed |
| `pipeline.py` | Embeds what is new or changed and removes what is gone |

## Good to know

- Each batch is saved as soon as it is embedded, so a run stopped by a rate limit carries on
  where it left off.
- If you change the embedding model, use a new collection name. Vectors from different models
  can't be compared.

[Back to the main README](../../../README.md)
