"""The interface for recording how each answer was made, and a version that records nothing.

Text (questions, prompts, answers) is passed only as `input` and `output`, never as metadata
or in names, so an implementation can leave it out in one place.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any, Literal, Protocol

Kind = Literal["chain", "retriever", "embedding", "generation"]
STOPPED_EARLY = "stopped early"


class Span(Protocol):
    """One timed piece of work."""

    def update(
        self,
        *,
        output: str | None = None,
        metadata: Mapping[str, Any] | None = None,
        usage: Mapping[str, int] | None = None,  # token counts
    ) -> None: ...

    def first_token(self) -> None:
        """Mark the moment a streamed reply started to arrive."""
        ...

    def end(self, *, problem: str | None = None) -> None:
        """Finish. problem is a short label such as an exception's class name; exception
        messages are left out because they can include internal addresses or user text.
        """
        ...


class Tracer(Protocol):
    def start_question(self, question: str, *, conversation_id: str) -> Span:
        """The top-level span for one question."""
        ...

    def inside(self, parent: Span):
        """Context manager: spans started in this block, on this thread, belong to parent."""
        ...

    def start(
        self, name: str, kind: Kind, *, input: str | None = None, model: str | None = None
    ) -> Span: ...


@contextmanager
def ending(span: Span) -> Iterator[Span]:
    """End the span when the block finishes, noting a failure or an early stop."""
    try:
        yield span
    except GeneratorExit:  # e.g. the visitor closed the page while the answer was streaming
        span.end(problem=STOPPED_EARLY)
        raise
    except BaseException as exc:
        span.end(problem=type(exc).__name__)
        raise
    span.end()


class _NoSpan:
    def update(self, *, output=None, metadata=None, usage=None) -> None:
        pass

    def first_token(self) -> None:
        pass

    def end(self, *, problem=None) -> None:
        pass


class _NoTracing:
    def start_question(self, question, *, conversation_id) -> Span:
        return _NoSpan()

    @contextmanager
    def inside(self, parent) -> Iterator[None]:
        yield

    def start(self, name, kind, *, input=None, model=None) -> Span:
        return _NoSpan()


NO_TRACING: Tracer = _NoTracing()
