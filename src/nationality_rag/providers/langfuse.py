"""Langfuse implementation of Tracer. Spans are sent from a background thread."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

from langfuse import Langfuse, is_langfuse_span, propagate_attributes
from opentelemetry import trace

from nationality_rag.core.tracing import STOPPED_EARLY


def langfuse_client(
    public_key: str, secret_key: str, base_url: str, environment: str, **options
) -> Langfuse:
    return Langfuse(
        public_key=public_key,
        secret_key=secret_key,
        base_url=base_url,
        environment=environment,
        # Only spans made here. By default Langfuse also sends spans from other AI
        # libraries, which could include text that capture_text is meant to keep back.
        should_export_span=is_langfuse_span,
        **options,
    )


class _LangfuseSpan:
    def __init__(self, observation, session_id: str | None, capture_text: bool) -> None:
        self.observation = observation
        self.session_id = session_id
        self._capture_text = capture_text

    def update(self, *, output=None, metadata=None, usage=None) -> None:
        fields = {
            "output": output if self._capture_text else None,
            "metadata": dict(metadata) if metadata else None,
            "usage_details": dict(usage) if usage else None,
        }
        self.observation.update(**{k: v for k, v in fields.items() if v is not None})

    def first_token(self) -> None:
        self.observation.update(completion_start_time=datetime.now(UTC))

    def end(self, *, problem=None) -> None:
        if problem:
            level = "WARNING" if problem == STOPPED_EARLY else "ERROR"
            self.observation.update(level=level, status_message=problem)
        self.observation.end()


class LangfuseTracer:
    def __init__(self, client: Langfuse, *, capture_text: bool) -> None:
        """Questions, prompts and answers are only sent if capture_text is set."""
        self._client = client
        self._capture_text = capture_text

    def start_question(self, question: str, *, conversation_id: str) -> _LangfuseSpan:
        with propagate_attributes(session_id=conversation_id, trace_name="question"):
            return self._start("question", "chain", question, None, conversation_id)

    @contextmanager
    def inside(self, parent: _LangfuseSpan) -> Iterator[None]:
        # Entered on the thread doing the work: LangGraph and the web server both move
        # between threads, so the parent can't be left to ambient context.
        # Exceptions are not recorded here, because their messages would be sent too.
        with (
            trace.use_span(
                parent.observation._otel_span,
                record_exception=False,
                set_status_on_exception=False,
            ),
            propagate_attributes(session_id=parent.session_id, trace_name="question"),
        ):
            yield

    def start(self, name, kind, *, input=None, model=None) -> _LangfuseSpan:
        return self._start(name, kind, input, model, None)

    def _start(self, name, kind, input, model, session_id) -> _LangfuseSpan:
        fields = {"input": input if self._capture_text else None, "model": model}
        observation = self._client.start_observation(
            name=name, as_type=kind, **{k: v for k, v in fields.items() if v is not None}
        )
        return _LangfuseSpan(observation, session_id, self._capture_text)
