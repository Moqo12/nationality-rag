"""Gemini implementations of Embedder and LLM."""

from __future__ import annotations

from collections.abc import Iterator, Sequence

from google import genai
from google.genai import errors, types
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from nationality_rag.core.domain import Chunk


def _is_transient(exc: BaseException) -> bool:
    return isinstance(exc, errors.APIError) and (exc.code == 429 or exc.code >= 500)


# The free tier is rate limited, so back off for up to about two minutes.
_retry = retry(
    reraise=True,
    retry=retry_if_exception(_is_transient),
    stop=stop_after_attempt(6),
    wait=wait_exponential(multiplier=4, max=60),
)


class GeminiEmbedder:
    def __init__(self, client: genai.Client, model: str, dimensions: int) -> None:
        self._client = client
        self._model = model
        self._config = types.EmbedContentConfig(output_dimensionality=dimensions)

    def embed_documents(self, chunks: Sequence[Chunk]) -> list[list[float]]:
        # gemini-embedding-2 takes the task as a text prefix, not a task_type field.
        return self._embed(
            [
                f"title: {' > '.join(filter(None, (c.title, c.section_path))) or 'none'} "
                f"| text: {c.text}"
                for c in chunks
            ]
        )

    def embed_query(self, question: str) -> list[float]:
        return self._embed([f"task: question answering | query: {question}"])[0]

    @_retry
    def _embed(self, texts: list[str]) -> list[list[float]]:
        # A plain list of strings would come back as ONE combined vector, so each text is
        # wrapped in its own Content.
        response = self._client.models.embed_content(
            model=self._model,
            contents=[types.Content(parts=[types.Part.from_text(text=t)]) for t in texts],
            config=self._config,
        )
        if len(response.embeddings) != len(texts):
            raise RuntimeError(
                f"expected {len(texts)} embeddings, got {len(response.embeddings)}"
            )
        return [e.values for e in response.embeddings]


class GeminiLLM:
    def __init__(self, client: genai.Client, model: str) -> None:
        self._client = client
        self._model = model

    @_retry
    def generate(self, *, system: str, prompt: str) -> str:
        response = self._client.models.generate_content(
            model=self._model,
            contents=prompt,
            config=types.GenerateContentConfig(system_instruction=system),
        )
        return response.text or ""

    def stream(self, *, system: str, prompt: str) -> Iterator[str]:
        first, rest = self._open_stream(system, prompt)
        yield first
        for chunk in rest:
            if chunk.text:
                yield chunk.text

    @_retry
    def _open_stream(self, system: str, prompt: str):
        # Retried only until the first piece arrives: text already shown can't be taken back.
        chunks = iter(
            self._client.models.generate_content_stream(
                model=self._model,
                contents=prompt,
                config=types.GenerateContentConfig(system_instruction=system),
            )
        )
        first = next(chunks, None)
        return (first.text or "") if first else "", chunks
