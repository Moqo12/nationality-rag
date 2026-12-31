# nationality-rag

Answers questions about UK nationality law, with a cited source for every point. It draws on
the British Nationality Act 1981, GOV.UK citizenship guidance and Home Office caseworker
guidance.

**Live:** https://nationality-rag.onrender.com (free hosting, so the first visit after a quiet
spell can take up to a minute)

Not legal advice: answers are AI-generated and can be wrong.

Adapted from `proxy-rag`, a sibling project doing RAG over SEC filings. The chunking
strategies and the shape of the pipeline carry over; ingestion is new.

## Architecture

```mermaid
flowchart LR
  subgraph offline["Offline, run by hand"]
    sources["GOV.UK pages<br/>caseworker PDFs<br/>BNA 1981"] -->|ingest| sqlite[("SQLite<br/>documents, chunks")]
    sqlite -->|"index<br/>(Gemini embeddings)"| qdrant[("Qdrant<br/>511 chunks")]
  end
  subgraph online["Online, on Render"]
    browser["React app<br/>(assistant-ui)"] -->|"questions, streamed answers"| api["FastAPI"]
    api --> agent["LangGraph agent"]
    agent -->|search| qdrant
    agent -->|"write answer"| gemini["Gemini"]
    agent <-->|"conversation state"| postgres[("Supabase Postgres")]
    api -->|"history, ratings"| postgres
    api -.->|"timings, tokens, scores (optional)"| langfuse["Langfuse"]
    browser -->|"optional sign-in"| auth["Supabase Auth"]
    api -->|"check token"| auth
  end
```

## How a question is answered

1. **Personal details are removed** (emails, phone numbers, National Insurance, passport and
   Home Office reference numbers, postcodes) before the question is stored or sent anywhere.
2. **Greetings** get a short introduction instead of a search.
3. **Follow-ups are rewritten** into a standalone question using the conversation so far,
   for example "does that apply to people born in the UK?" becomes a question about
   deprivation of citizenship.
4. **Search:** the six closest chunks are fetched from Qdrant. If none scores above 0.60, the
   question is refused without calling the model.
5. **Answer:** Gemini writes an answer from those chunks only, citing them as `[1]`, `[2]`.
   An answer with no valid citation is replaced with a refusal. Citations are renumbered in
   order of use.
6. Questions about the asker's own situation get a notice to speak to a regulated adviser.

The answer streams to the browser as it is written.

## Data and privacy

| Where | What | Kept for |
|---|---|---|
| SQLite (local file) | Source documents and their chunks | Until the next `ingest` |
| Qdrant | One embedding per chunk, with its text and citation details | Until the next `index` |
| Supabase: LangGraph checkpoint tables | Each conversation's state, so follow-ups work | 30 days after last use |
| Supabase: `conversations`, `conversation_turns` | Owner, title, and for signed-in users each question (personal details removed) and answer with sources | 30 days after last use |
| Supabase: `answer_feedback` | 👍/👎 ratings and the answer rated | 30 days |
| Langfuse, if set up | Timings, token counts, chunk ids and scores, outcome and the conversation's id. No question or answer text unless `NATIONALITY_RAG_LANGFUSE_CAPTURE_TEXT` is on | Set in Langfuse; deleting a conversation here doesn't delete its traces |
| Supabase Auth | Signed-in users' email address | Until the account is deleted |
| Browser | Signed-out users' conversation list | Until cleared |

Row level security is on for every table with no policies, so Supabase's public API can't
read them; the server connects as the owner. Signed-in users can delete a conversation, or
their account and everything stored with it. The policy shown to users is
[`web/public/privacy.html`](web/public/privacy.html).

## Running it locally

```bash
uv sync
cp .env.example .env    # then fill it in, see below
cd web && npm install && npm run build && cd ..
uv run uvicorn nationality_rag.api.app:app --reload    # http://127.0.0.1:8000
```

For frontend work, also run `npm run dev` in `web/` (http://localhost:5173, which proxies
`/api` to port 8000).

### Settings (`.env`)

| Variable | Needed for |
|---|---|
| `NATIONALITY_RAG_HTTP_USER_AGENT` | `ingest`: GOV.UK and legislation.gov.uk ask clients to identify themselves |
| `GEMINI_API_KEY` | `index` and answering |
| `NATIONALITY_RAG_QDRANT_URL`, `NATIONALITY_RAG_QDRANT_API_KEY` | `index` and answering |
| `NATIONALITY_RAG_DATABASE_URL` | Keeping conversations between restarts, ratings and sign-in. Without it, conversations are kept in memory |
| `NATIONALITY_RAG_SUPABASE_URL`, `NATIONALITY_RAG_SUPABASE_PUBLISHABLE_KEY` | Sign-in. Off unless both are set, along with the database |
| `NATIONALITY_RAG_SUPABASE_SECRET_KEY` | Deleting accounts |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL` | Tracing. Off unless both keys are set |
| `NATIONALITY_RAG_TRUSTED_PROXY_HOPS` | Set to `1` behind a host's load balancer, so request limits see each visitor's address |

Other settings, such as request limits and the relevance cut-off, are in
[`config.py`](src/nationality_rag/config.py).

### Commands

```bash
uv run nationality-rag ingest     # fetch, convert and chunk all sources into data/ (free, keyless APIs)
uv run nationality-rag index      # embed new or changed chunks into Qdrant (calls Gemini)
uv run nationality-rag ask "When can someone be deprived of citizenship?"
uv run nationality-rag chat       # a conversation in the terminal; follow-ups work
```

`index` only embeds chunks that are new or changed and saves each batch as it goes, so a
run stopped by a rate limit resumes where it left off. Use a new collection name if you
change the embedding model. `data/` is not committed; run `ingest` to rebuild it.

## Tracing

With Langfuse keys set, each question from the site or the terminal becomes one trace: the
follow-up rewrite, the search with every chunk's score, and the Gemini calls with token counts
and time to first token. Questions in a conversation are grouped as a session, and refusals
and failures are marked. `index` is not traced.

Question and answer text is left out by default. Set
`NATIONALITY_RAG_LANGFUSE_CAPTURE_TEXT=true` locally to see it; before doing so on the live
site, update the privacy page, which says it isn't sent. Set
`NATIONALITY_RAG_LANGFUSE_ENVIRONMENT=production` on the live site to keep its traces apart.

## Sources

- **GOV.UK Content API** (`gov.uk/api/content/...`, no key): 9 guidance pages, such as
  `/british-citizenship` and the multi-part `/apply-citizenship-spouse`.
- **Home Office caseworker guidance**: 4 PDFs attached to GOV.UK publication pages, chunked
  one page at a time.
- **British Nationality Act 1981**: XML from legislation.gov.uk, chunked one section at a
  time, plus Schedule paragraphs. Text that inserts amendments into other Acts is skipped.

That's 14 documents and 511 chunks.

## Deployment

The [`Dockerfile`](Dockerfile) builds the React app, then serves it and the API from one
FastAPI process on `$PORT`. The live site is a Render free web service built from `master`,
with the settings above set in Render. Use Supabase's **Session pooler** connection string:
Render can't reach Supabase's direct address.

Sign-in also needs:
- **Supabase → Authentication → URL Configuration:** the site's address as Site URL and
  Redirect URL, plus `http://127.0.0.1:8000` for local testing.
- **Google sign-in:** a Web OAuth client in Google Cloud whose redirect URI is the callback
  URL from Supabase's Google provider page, and a published consent screen with the privacy
  page as its privacy policy.

## Tests

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

The tests make no network calls. `tests/test_postgres.py` runs the conversation store
against a real, empty Postgres when `TEST_DATABASE_URL` is set; never point it at a database
with real data. CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs the tests
with a Postgres service, the web build and `docker build` on every pull request.

## How the code is split

Each folder has its own README with a diagram of what happens inside it.

```mermaid
flowchart LR
    subgraph asking["Each time someone asks"]
        web["web<br/>React page"] -->|question| api["api<br/>checks, streams"]
        api -->|question| generation["generation<br/>writes answers"]
    end
    subgraph updating["When you update the sources"]
        sources["GOV.UK pages, PDFs<br/>and the Act"] --> ingestion["ingestion<br/>fetches, splits"]
        ingestion -->|SQLite| indexing["indexing<br/>embeds, saves"]
    end
    generation -->|uses| core["core<br/>interfaces, data types"]
    indexing -->|uses| core
    providers["providers<br/>one file per service"] -.->|implements| core
    providers -->|calls| services["Gemini, Qdrant,<br/>Postgres, Langfuse"]
```

| Path | Role |
|---|---|
| [`src/nationality_rag/ingestion/`](src/nationality_rag/ingestion/README.md) | Fetch, parse, chunk and store the sources |
| [`src/nationality_rag/indexing/`](src/nationality_rag/indexing/README.md) | Read stored chunks, embed them and load the vector store |
| [`src/nationality_rag/generation/`](src/nationality_rag/generation/README.md) | Answer a question: `steps.py` is plain Python, `graph.py` wires it with LangGraph, `guards.py` holds the input checks |
| [`src/nationality_rag/providers/`](src/nationality_rag/providers/README.md) | Gemini, Qdrant, Postgres and Langfuse implementations |
| [`src/nationality_rag/api/`](src/nationality_rag/api/README.md) | HTTP API, sign-in checks and request limits |
| [`src/nationality_rag/core/`](src/nationality_rag/core/README.md) | Data types and the `Embedder` / `LLM` / `VectorStore` / `Tracer` interfaces |
| `src/nationality_rag/wiring.py` | The only place that chooses implementations from settings |
| [`web/`](web/README.md) | The React app: in `src/`, `runtime.ts` connects assistant-ui to the API, `account.ts` handles sign-in |

## Plan and status

| Week | Plan | Status |
|---|---|---|
| 1 | Ingestion | Done |
| 2 | Vector store and cited answers | Done, plus chat, streaming, guardrails and saved conversations |
| 3 | About 50 test questions across six types, RAGAS baseline scores | Next |
| 4 | Hybrid search, reranker, as-of-date filter, ranking by source authority, each measured | Not started |
| 5 | Questions about changes between guidance versions; an eligibility checker that cites each rule | Not started |
| 6 | Web app, Docker, deployment, README | Mostly done: React app with optional sign-in, live on Render. Eval table and demo GIF to come |

## Known limitations

- **Gemini's free tier** sometimes returns "high demand" errors. They're retried until the
  answer starts; one that arrives mid-answer shows an error, and asking again usually works.
- **Request limits** are kept in memory, so they reset when the server restarts.
- **Supabase's built-in email sender** only sends a few sign-in emails an hour.
- **No evaluation yet:** answer quality hasn't been measured. That's week 3.
