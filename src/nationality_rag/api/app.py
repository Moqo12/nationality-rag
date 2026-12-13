"""HTTP API for the web UI. Also serves the built React app from web/dist, if present."""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from functools import lru_cache
from typing import Annotated, Any, Literal

from fastapi import FastAPI, HTTPException, Path, Request
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints

from nationality_rag import wiring
from nationality_rag.api.auth import InvalidToken, SupabaseAuth
from nationality_rag.api.limits import RateLimiter
from nationality_rag.config import REPO_ROOT, settings
from nationality_rag.core.domain import Answer
from nationality_rag.generation import guards

logger = logging.getLogger(__name__)


# Set by the browser (one per chat thread) or by the server for a new conversation.
_CONVERSATION_ID = r"^[A-Za-z0-9_-]{1,100}$"
ConversationId = Annotated[str, StringConstraints(pattern=_CONVERSATION_ID)]
ConversationPath = Annotated[str, Path(pattern=_CONVERSATION_ID)]
_TITLE_LENGTH = 60
_CLEANUP_EVERY_SECONDS = 60 * 60


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    conversation_id: ConversationId | None = None


class FeedbackRequest(BaseModel):
    conversation_id: ConversationId
    rating: Literal["positive", "negative"]
    answer: str = Field(min_length=1, max_length=20_000)


class SourceOut(BaseModel):
    number: int
    title: str
    section: str | None
    url: str
    version: str | None
    text: str


class ChatResponse(BaseModel):
    conversation_id: str
    answer: str
    read_as: str | None  # set when a follow-up was rewritten
    refused: bool
    sources: list[SourceOut]
    notices: list[str]


class RenameRequest(BaseModel):
    title: str = Field(min_length=1, max_length=100)


class ConversationOut(BaseModel):
    id: str
    title: str | None
    last_active: str


class TurnOut(BaseModel):
    question: str
    response: ChatResponse


def create_app(
    build_agent: Callable = wiring.build_agent,
    build_conversations: Callable = wiring.build_conversations,
    build_auth: Callable = wiring.build_auth,
) -> FastAPI:
    """build_conversations returns the conversation store, or None to keep conversations in
    memory only. build_agent receives that store. build_auth returns the sign-in checker,
    or None when sign-in isn't set up; it is only used together with a store.
    """
    app = FastAPI(title="nationality-rag")
    # Built on first use, so the server starts even if a key or the database is missing.
    get_conversations = lru_cache(maxsize=1)(build_conversations)
    get_agent = lru_cache(maxsize=1)(lambda: build_agent(get_conversations()))
    auth: SupabaseAuth | None = build_auth()
    limiter = RateLimiter(
        per_minute=settings.api_questions_per_minute, per_day_total=settings.api_questions_per_day
    )
    feedback_limiter = RateLimiter(per_minute=20, per_day_total=2_000)
    cleanup = {"last": float("-inf"), "lock": threading.Lock()}

    def track(conversation_id: str, user_id: str | None) -> bool:
        """Record activity, and delete expired conversations at most once an hour.

        False if the conversation belongs to someone else.
        """
        conversations = get_conversations()
        if conversations is None:
            return True
        if not conversations.claim(conversation_id, user_id):
            return False
        with cleanup["lock"]:
            if time.monotonic() - cleanup["last"] < _CLEANUP_EVERY_SECONDS:
                return True
            cleanup["last"] = time.monotonic()
        try:
            deleted = conversations.delete_expired()
            logger.info("deleted %d expired conversations", deleted)
        except Exception:
            logger.exception("could not delete expired conversations")
        return True

    def current_user(request: Request) -> str | None:
        """The signed-in user's id, or None for a visitor who isn't signed in."""
        header = request.headers.get("authorization")
        if not header:
            return None
        scheme, _, token = header.partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise HTTPException(401, "Please sign in again.")
        if auth is None:
            raise HTTPException(503, "Sign-in isn't available right now.")
        try:
            return auth.user_id(token)
        except InvalidToken:
            raise HTTPException(401, "Please sign in again.") from None
        except Exception:
            logger.exception("could not check sign-in")
            raise HTTPException(503, "Sign-in isn't available right now.") from None

    def signed_in(request: Request) -> tuple[str, Any]:
        """The user and the conversation store, for requests that need an account."""
        user_id = current_user(request)
        if user_id is None:
            raise HTTPException(401, "Please sign in.")
        conversations = get_conversations()
        if conversations is None:
            raise HTTPException(503, "Sign-in isn't available right now.")
        return user_id, conversations

    def save_turn(conversation_id: str, user_id: str | None, question: str, response) -> None:
        """Keep a signed-in user's question and answer, so their history can be shown on
        any device. Personal details are removed first, as they are everywhere else.
        """
        conversations = get_conversations()
        if user_id is None or conversations is None:
            return
        question, _ = guards.redact_personal_details(question)
        title = question if len(question) <= _TITLE_LENGTH else question[: _TITLE_LENGTH - 1] + "…"
        try:
            conversations.record_turn(
                conversation_id, question, response.model_dump(mode="json"), title
            )
        except Exception:
            logger.exception("could not save the answer to the user's history")

    @app.get("/api/meta")
    def meta() -> dict[str, Any]:
        sign_in = None
        if auth is not None:
            sign_in = {"url": auth.url, "publishable_key": auth.publishable_key}
        return {"sources_last_checked": settings.sources_last_checked, "auth": sign_in}

    def admit(body: ChatRequest, request: Request) -> tuple[str, str, str | None]:
        question = body.question.strip()
        if not question:
            raise HTTPException(422, "Please type a question.")
        user_id = current_user(request)
        visitor = f"user:{user_id}" if user_id else _client_address(request)
        if not limiter.allow(visitor):
            raise HTTPException(429, "Too many questions for now. Please try again later.")
        conversation_id = body.conversation_id or str(uuid.uuid4())
        try:
            allowed = track(conversation_id, user_id)
        except Exception:
            logger.exception("could not record the conversation")
            raise HTTPException(502, _FAILED) from None
        if not allowed:
            raise HTTPException(404, "Conversation not found.")
        return question, conversation_id, user_id

    @app.post("/api/chat")
    def chat(body: ChatRequest, request: Request) -> ChatResponse:
        question, conversation_id, user_id = admit(body, request)
        try:
            answer: Answer = get_agent().ask(question, conversation_id=conversation_id)
        except Exception:
            # Details go to the server log only; they can include internal addresses.
            logger.exception("could not answer")
            raise HTTPException(502, _FAILED) from None
        response = _response(question, conversation_id, answer)
        save_turn(conversation_id, user_id, question, response)
        return response

    @app.post("/api/chat/stream")
    def chat_stream(body: ChatRequest, request: Request) -> StreamingResponse:
        """Newline-delimited JSON: {"type": "text", "text": answer so far} while the answer
        is written, then {"type": "done", ...ChatResponse} or {"type": "error", "detail"}.
        """
        question, conversation_id, user_id = admit(body, request)

        def events() -> Iterator[str]:
            try:
                for event in get_agent().stream(question, conversation_id=conversation_id):
                    if isinstance(event, str):
                        yield json.dumps({"type": "text", "text": event}) + "\n"
                    else:
                        response = _response(question, conversation_id, event)
                        save_turn(conversation_id, user_id, question, response)
                        done = response.model_dump(mode="json")
                        yield json.dumps({"type": "done", **done}) + "\n"
            except Exception:
                logger.exception("could not answer")
                yield json.dumps({"type": "error", "detail": _FAILED}) + "\n"

        return StreamingResponse(events(), media_type="application/x-ndjson")

    @app.post("/api/feedback")
    def feedback(body: FeedbackRequest, request: Request) -> dict[str, bool]:
        """Store a rating of an answer. The answer text is stored with it, so ratings can be
        reviewed later; personal identifiers are removed first.
        """
        if not feedback_limiter.allow(_client_address(request)):
            raise HTTPException(429, "Too many ratings for now.")
        try:
            conversations = get_conversations()
            if conversations is None:
                return {"stored": False}
            answer, _ = guards.redact_personal_details(body.answer)
            conversations.record_feedback(body.conversation_id, body.rating, answer)
        except Exception:
            logger.exception("could not store feedback")
            raise HTTPException(502, "Could not save your rating.") from None
        return {"stored": True}

    # Conversation history of signed-in users. Each request only sees the user's own.

    @app.get("/api/conversations")
    def list_conversations(request: Request) -> dict[str, list[ConversationOut]]:
        user_id, conversations = signed_in(request)
        rows = _stored(lambda: conversations.list_for(user_id))
        return {"conversations": [_conversation(row) for row in rows]}

    @app.post("/api/conversations")
    def create_conversation(request: Request) -> ConversationOut:
        user_id, conversations = signed_in(request)
        conversation_id = _stored(lambda: conversations.create(user_id))
        return _conversation(_stored(lambda: conversations.get(user_id, conversation_id)))

    @app.get("/api/conversations/{conversation_id}")
    def get_conversation(conversation_id: ConversationPath, request: Request) -> ConversationOut:
        user_id, conversations = signed_in(request)
        row = _stored(lambda: conversations.get(user_id, conversation_id))
        if row is None:
            raise HTTPException(404, "Conversation not found.")
        return _conversation(row)

    @app.get("/api/conversations/{conversation_id}/turns")
    def conversation_turns(
        conversation_id: ConversationPath, request: Request
    ) -> dict[str, list[TurnOut]]:
        user_id, conversations = signed_in(request)
        rows = _stored(lambda: conversations.turns(user_id, conversation_id))
        if rows is None:
            raise HTTPException(404, "Conversation not found.")
        return {"turns": [TurnOut(**row) for row in rows]}

    @app.patch("/api/conversations/{conversation_id}")
    def rename_conversation(
        conversation_id: ConversationPath, body: RenameRequest, request: Request
    ) -> dict[str, bool]:
        user_id, conversations = signed_in(request)
        title = body.title.strip() or "Untitled"
        if not _stored(lambda: conversations.rename(user_id, conversation_id, title)):
            raise HTTPException(404, "Conversation not found.")
        return {"renamed": True}

    @app.delete("/api/conversations/{conversation_id}")
    def delete_conversation(conversation_id: ConversationPath, request: Request) -> dict[str, bool]:
        user_id, conversations = signed_in(request)
        if not _stored(lambda: conversations.delete(user_id, conversation_id)):
            raise HTTPException(404, "Conversation not found.")
        return {"deleted": True}

    @app.delete("/api/account")
    def delete_account(request: Request) -> dict[str, bool]:
        """Delete everything stored for the user, then the sign-in account itself."""
        user_id, conversations = signed_in(request)
        _stored(lambda: conversations.delete_user(user_id))
        try:
            auth.delete_user(user_id)
        except Exception:
            logger.exception("could not delete the sign-in account")
            raise HTTPException(
                502, "Your conversations were deleted, but your account wasn't. Please try again."
            ) from None
        return {"deleted": True}

    dist = REPO_ROOT / "web" / "dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True), name="web")
    return app


_FAILED = "Could not get an answer. Please try again."


def _stored(call: Callable[[], Any]) -> Any:
    """Run a conversation-store call, turning a database failure into a plain 502."""
    try:
        return call()
    except Exception:
        logger.exception("conversation store failed")
        raise HTTPException(502, "Something went wrong. Please try again.") from None


def _conversation(row: dict[str, Any]) -> ConversationOut:
    last_active = row["last_active"]
    return ConversationOut(
        id=row["conversation_id"],
        title=row["title"],
        last_active=last_active if isinstance(last_active, str) else last_active.isoformat(),
    )


def _client_address(request: Request) -> str:
    """The visitor's address. Behind proxies, each one appends the address it received the
    request from to X-Forwarded-For, so the entry added by the outermost trusted proxy is
    the real visitor; anything to its left could have been typed by the visitor.
    """
    hops = settings.trusted_proxy_hops
    forwarded = request.headers.get("x-forwarded-for")
    if hops > 0 and forwarded:
        addresses = [a.strip() for a in forwarded.split(",") if a.strip()]
        if addresses:
            return addresses[-min(hops, len(addresses))]
    return request.client.host if request.client else "unknown"


def _response(question: str, conversation_id: str, answer: Answer) -> ChatResponse:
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
        notices=list(answer.notices),
    )


app = create_app()
