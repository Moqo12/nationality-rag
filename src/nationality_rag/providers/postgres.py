"""Conversation memory, activity, saved answers and ratings in Postgres (Supabase).

LangGraph's Postgres checkpointer stores each conversation's state. Our own tables record
who owns a conversation and when it was last used, so it can be deleted after the
retention period; the questions and answers of signed-in users, so their conversation list
can be shown on any device; and the ratings people give answers. Row level security is
turned on for every table, with no policies, so Supabase's public API can't read them; the
server connects as the owner.

A conversation's owner is a Supabase Auth user id, or NULL for one started while signed
out. Only its owner can continue it, so an owned conversation can't be continued while
signed out, and a signed-out one can't be taken over by signing in.
"""

from __future__ import annotations

import uuid
from typing import Any

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.serde.base import SerializerProtocol
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

_TABLES_SQL = """
CREATE TABLE IF NOT EXISTS conversations (
    conversation_id TEXT PRIMARY KEY,
    last_active     TIMESTAMPTZ NOT NULL DEFAULT now()
);
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS user_id TEXT;
ALTER TABLE conversations ADD COLUMN IF NOT EXISTS title TEXT;
CREATE INDEX IF NOT EXISTS conversations_user_idx ON conversations (user_id, last_active);
CREATE TABLE IF NOT EXISTS conversation_turns (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations ON DELETE CASCADE,
    question        TEXT NOT NULL,
    response        JSONB NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS conversation_turns_conversation_idx
    ON conversation_turns (conversation_id, id);
CREATE TABLE IF NOT EXISTS answer_feedback (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    rating          TEXT NOT NULL CHECK (rating IN ('positive', 'negative')),
    answer          TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS answer_feedback_created_idx ON answer_feedback (created_at);
"""

_PRIVATE_TABLES = (
    "conversations",
    "conversation_turns",
    "answer_feedback",
    "checkpoints",
    "checkpoint_blobs",
    "checkpoint_writes",
    "checkpoint_migrations",
)


class PostgresConversations:
    def __init__(self, url: str, *, serde: SerializerProtocol, retention_days: int) -> None:
        # prepare_threshold=None: Supabase's poolers don't support prepared statements.
        self._pool = ConnectionPool(
            url,
            min_size=1,
            max_size=4,
            kwargs={"autocommit": True, "prepare_threshold": None, "row_factory": dict_row},
            open=True,
        )
        self.checkpointer = PostgresSaver(self._pool, serde=serde)
        self._retention_days = retention_days

    def setup(self) -> None:
        """Create the tables if missing and keep them private. Safe to run every start."""
        self.checkpointer.setup()
        with self._pool.connection() as conn:
            conn.execute(_TABLES_SQL)
            for table in _PRIVATE_TABLES:
                conn.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")

    def claim(self, conversation_id: str, user_id: str | None) -> bool:
        """Record activity on a conversation, starting it for user_id if it is new.

        False if it belongs to someone else, in which case nothing is changed.
        """
        with self._pool.connection() as conn:
            row = conn.execute(
                "INSERT INTO conversations (conversation_id, user_id) VALUES (%s, %s) "
                "ON CONFLICT (conversation_id) DO UPDATE SET last_active = now() "
                "WHERE conversations.user_id IS NOT DISTINCT FROM excluded.user_id "
                "RETURNING conversation_id",
                (conversation_id, user_id),
            ).fetchone()
        return row is not None

    def create(self, user_id: str) -> str:
        conversation_id = str(uuid.uuid4())
        with self._pool.connection() as conn:
            conn.execute(
                "INSERT INTO conversations (conversation_id, user_id) VALUES (%s, %s)",
                (conversation_id, user_id),
            )
        return conversation_id

    def record_turn(
        self, conversation_id: str, question: str, response: dict[str, Any], title: str
    ) -> None:
        """Save a question and its answer. The first one also names the conversation."""
        with self._pool.connection() as conn:
            conn.execute(
                "INSERT INTO conversation_turns (conversation_id, question, response) "
                "VALUES (%s, %s, %s)",
                (conversation_id, question, Jsonb(response)),
            )
            conn.execute(
                "UPDATE conversations SET title = %s WHERE conversation_id = %s AND title IS NULL",
                (title, conversation_id),
            )

    def list_for(self, user_id: str, limit: int = 200) -> list[dict[str, Any]]:
        """The user's conversations, most recently used first."""
        with self._pool.connection() as conn:
            return conn.execute(
                "SELECT conversation_id, title, last_active FROM conversations "
                "WHERE user_id = %s ORDER BY last_active DESC LIMIT %s",
                (user_id, limit),
            ).fetchall()

    def get(self, user_id: str, conversation_id: str) -> dict[str, Any] | None:
        with self._pool.connection() as conn:
            return conn.execute(
                "SELECT conversation_id, title, last_active FROM conversations "
                "WHERE user_id = %s AND conversation_id = %s",
                (user_id, conversation_id),
            ).fetchone()

    def turns(self, user_id: str, conversation_id: str) -> list[dict[str, Any]] | None:
        """The saved questions and answers, oldest first; None if the user doesn't own it."""
        if self.get(user_id, conversation_id) is None:
            return None
        with self._pool.connection() as conn:
            return conn.execute(
                "SELECT question, response FROM conversation_turns "
                "WHERE conversation_id = %s ORDER BY id",
                (conversation_id,),
            ).fetchall()

    def rename(self, user_id: str, conversation_id: str, title: str) -> bool:
        with self._pool.connection() as conn:
            row = conn.execute(
                "UPDATE conversations SET title = %s "
                "WHERE user_id = %s AND conversation_id = %s RETURNING conversation_id",
                (title, user_id, conversation_id),
            ).fetchone()
        return row is not None

    def delete(self, user_id: str, conversation_id: str) -> bool:
        """Delete one of the user's conversations, with its history and ratings."""
        if self.get(user_id, conversation_id) is None:
            return False
        self._delete_conversation(conversation_id)
        return True

    def delete_user(self, user_id: str) -> int:
        """Delete all the user's conversations. Returns how many there were."""
        with self._pool.connection() as conn:
            ids = [
                row["conversation_id"]
                for row in conn.execute(
                    "SELECT conversation_id FROM conversations WHERE user_id = %s", (user_id,)
                )
            ]
        for conversation_id in ids:
            self._delete_conversation(conversation_id)
        return len(ids)

    def _delete_conversation(self, conversation_id: str) -> None:
        self.checkpointer.delete_thread(conversation_id)
        with self._pool.connection() as conn:
            conn.execute(
                "DELETE FROM answer_feedback WHERE conversation_id = %s", (conversation_id,)
            )
            # Its saved turns go with it (ON DELETE CASCADE).
            conn.execute("DELETE FROM conversations WHERE conversation_id = %s", (conversation_id,))

    def record_feedback(self, conversation_id: str, rating: str, answer: str) -> None:
        with self._pool.connection() as conn:
            conn.execute(
                "INSERT INTO answer_feedback (conversation_id, rating, answer) VALUES (%s, %s, %s)",
                (conversation_id, rating, answer),
            )

    def delete_expired(self) -> int:
        """Delete conversations and ratings older than the retention period."""
        interval = f"{int(self._retention_days)} days"
        with self._pool.connection() as conn:
            expired = [
                row["conversation_id"]
                for row in conn.execute(
                    "SELECT conversation_id FROM conversations "
                    "WHERE last_active < now() - %s::interval",
                    (interval,),
                )
            ]
            conn.execute(
                "DELETE FROM answer_feedback WHERE created_at < now() - %s::interval", (interval,)
            )
        for conversation_id in expired:
            self._delete_conversation(conversation_id)
        return len(expired)

    def close(self) -> None:
        self._pool.close()
