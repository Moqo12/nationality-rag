# nationality-rag

RAG over UK nationality law and Home Office casework guidance: the British Nationality
Act 1981 (legislation.gov.uk), GOV.UK citizenship guidance pages, and Home Office
caseworker/policy guidance PDFs.

Adapted from `proxy-rag` (a sibling project doing RAG over SEC DEF 14A filings) - the
chunking strategies and overall shape of the pipeline carry over; ingestion is entirely
new, since none of these three sources look anything like an SEC filing.

## Six-week plan

- **Week 1 (this commit):** ingestion. Pull GOV.UK guidance pages, caseworker PDFs, and
  the BNA 1981 into `data/`, chunk each, and store every chunk with its
  `source_url` / `doc_type` / `version` / `published_date` / `section_path`. Raw files are
  always kept so everything downstream can be rebuilt without re-fetching.
- **Week 2:** embed chunks into a vector store, build a CLI that answers with inline
  citations.
- **Week 3:** a ~50-question golden eval set across six types (facts, multi-hop,
  date-sensitive, comparison, summarisation, should-refuse). Run RAGAS, commit baseline
  scores.
- **Week 4:** hybrid search (BM25 + dense), a reranker, an as-of-date filter, authority
  ranking - one at a time, re-evaluating after each, building a table of which change
  moved which metric.
- **Week 5:** version-diff questions ("what changed between caseworker guidance v4 and
  v5?"), plus a small eligibility-checker agent that cites each rule it applies.
- **Week 6:** a Streamlit UI with a "not legal advice / last checked" banner, Docker, a
  free-tier deploy, README with architecture diagram, eval table, and a demo GIF.

## Sources

- **GOV.UK Content API** (`gov.uk/api/content/{base_path}`, no key required) - guidance
  pages such as `/british-citizenship` and multi-part guides such as
  `/apply-citizenship-spouse`. See `ingestion/govuk_content.py` for the two page shapes
  handled (single `details.body` vs multi-part `details.parts`).
- **Home Office caseworker/policy guidance PDFs**, also served via the Content API as
  file attachments on GOV.UK publication pages (e.g.
  `government/publications/automatic-acquisition-nationality-policy-guidance`).
- **British Nationality Act 1981**, full text XML from `legislation.gov.uk`. Chunked one
  section (`<P1>`) at a time rather than by markdown header, since the Act's own section
  numbering is a more meaningful unit than anything header-splitting would infer.

## Setup

```bash
uv sync --all-extras --dev
cp .env.example .env
```

Fill in `.env`:
- `NATIONALITY_RAG_HTTP_USER_AGENT` - both GOV.UK and legislation.gov.uk ask automated
  clients to identify themselves, even though neither requires an API key.
- `OPENAI_API_KEY` / `NATIONALITY_RAG_QDRANT_URL` - not needed until Week 2.

## Running it

```bash
uv run nationality-rag ingest
```

Pulls every source into `data/raw` + `data/markdown`, chunks everything, and stores the
result in `data/nationality_rag.db`. All three sources are free, keyless APIs - this
makes real network calls but costs nothing.

## What's been verified vs. what's untested

`nationality-rag ingest` has been run end-to-end against all three live sources
(2026-11-29): 5 GOV.UK guidance pages, all 4 caseworker-guidance PDFs (108 page chunks
total - all four publications turned out to carry a PDF attachment, not just the one
pre-verified), and the full BNA 1981 (87 section chunks), for 10 documents / 383 chunks
in `data/nationality_rag.db`. That run caught a real bug: a handful of `<P1>` elements in
the live legislation XML carry no `id` attribute at all (duplicates of an id-bearing
section, e.g. section 2) - synthesizing a fallback id from the section number collided
with the real section's id and broke the `chunks.chunk_id` UNIQUE constraint.
`ingestion/legislation.py` now skips id-less `<P1>` elements instead of guessing a
fallback.

Not yet done:
- Week 1's "keep raw files so the data can be rebuilt" is satisfied for this run, but
  `data/` itself is gitignored (as it should be) - re-running `ingest` after a `git
  clone` is the way to regenerate it, not something committed to the repo.
- The other three caseworker-guidance publications in `GOVUK_CASEWORKER_PUBLICATIONS`
  worked on the first real run, but weren't re-verified ahead of time the way the first
  one was - `ingest_caseworker_pdfs` would skip (with a warning) anything that 404s or
  carries no PDF attachment rather than failing the whole run, it just didn't need to.
- Embedding, Qdrant upsert, LLM generation, citation resolution, and eval are Week 2+ and
  not started - this project doesn't yet have `providers/`, `retrieval/` or `eval/`
  modules; proxy-rag's versions of those are largely domain-agnostic and are the obvious
  starting point when Week 2 begins.

## Status against the plan

Week 1 (ingestion) is done and has been run for real, not just scaffolded: `tests/`
covers chunking, HTML->Markdown conversion, the GOV.UK content-shape extraction, the
legislation XML parser (against a trimmed real-structure fixture), and PDF page-chunk
assembly, all without network calls; `data/nationality_rag.db` is the result of an
actual live run. Weeks 2-6 are not started.
