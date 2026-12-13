"""HTTP API for the web UI. Also serves the built React app from web/dist, if present."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from functools import lru_cache

from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from nationality_rag import wiring
from nationality_rag.api.limits import RateLimiter
from nationality_rag.config import REPO_ROOT, settings
from nationality_rag.core.domain import Answer

logger = logging.getLogger(__name__)


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    conversation_id: uuid.UUID | None = None


class SourceOut(BaseModel):
    number: int
    title: str
    section: str | None
    url: str
    version: str | None
    text: str


class ChatResponse(BaseModel):
    conversation_id: uuid.UUID
    answer: str
    read_as: str | None  # set when a follow-up was rewritten
    refused: bool
    sources: list[SourceOut]


def create_app(build_agent: Callable = wiring.build_agent) -> FastAPI:
    app = FastAPI(title="nationality-rag")
    # Built on first use, so the server starts even if a key is missing.
    get_agent = lru_cache(maxsize=1)(build_agent)
    limiter = RateLimiter(
        per_minute=settings.api_questions_per_minute, per_day_total=settings.api_questions_per_day
    )

    @app.get("/api/meta")
    def meta() -> dict[str, str]:
        return {"sources_last_checked": settings.sources_last_checked}

    @app.post("/api/chat")
    def chat(body: ChatRequest, request: Request) -> ChatResponse:
        question = body.question.strip()
        if not question:
            raise HTTPException(422, "Please type a question.")
        if not limiter.allow(request.client.host if request.client else "unknown"):
            raise HTTPException(429, "Too many questions for now. Please try again later.")
        conversation_id = body.conversation_id or uuid.uuid4()
        try:
            answer: Answer = get_agent().ask(question, conversation_id=str(conversation_id))
        except Exception:
            # Details go to the server log only; they can include internal addresses.
            logger.exception("could not answer")
            raise HTTPException(502, "Could not get an answer. Please try again.") from None
        return ChatResponse(
            conversation_id=conversation_id,
            answer=answer.text,
            read_as=answer.question if answer.question != question else None,
            refused=answer.refused,
            sources=[
                SourceOut(
                    number=s.number,
                    title=s.chunk.title,
                    section=s.chunk.section_path,
                    url=s.chunk.source_url,
                    version=s.chunk.version,
                    text=s.chunk.text,
                )
                for s in answer.sources
            ],
        )

    dist = REPO_ROOT / "web" / "dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True), name="web")
    return app


app = create_app()
