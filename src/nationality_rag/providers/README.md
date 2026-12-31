# providers

One file per outside service. Each translates between the app and that service.

## How it works

Solid arrows are calls and dashed arrows are replies. The calls to each service are independent of one another.

```mermaid
sequenceDiagram
    participant C as Calling code
    participant G as gemini.py
    participant Q as qdrant.py
    participant P as postgres.py
    participant L as langfuse.py
    participant O as Online service
    C->>G: embed, generate or stream
    G->>L: start timing
    loop Up to 6 tries if busy or rate limited
        G->>O: call the Gemini API
        O-->>G: reply
    end
    G->>L: token counts, stop timing
    G-->>C: vector or text
    C->>Q: search(vector)
    Q->>O: query the Qdrant collection
    O-->>Q: points with scores
    Q-->>C: hits
    C->>P: claim, record_turn, delete
    P->>O: SQL to Supabase Postgres
    O-->>P: rows
    P-->>C: result
    L->>O: send traces in the background
```

## Files

| File | What it does |
|---|---|
| `gemini.py` | Embeddings and answers from Gemini, with retries |
| `qdrant.py` | Stores chunks in Qdrant and searches them |
| `postgres.py` | Conversations, saved answers and ratings |
| `langfuse.py` | Optional tracing. Off unless both Langfuse keys are set |

## Good to know

- A streamed answer is only retried until its first piece arrives, because text already shown
  can't be taken back.
- Embedding chunks for the index is not traced, and token counts are only recorded for written
  text.
- Question and answer text is left out of traces unless `NATIONALITY_RAG_LANGFUSE_CAPTURE_TEXT`
  is on.

[Back to the main README](../../../README.md)
