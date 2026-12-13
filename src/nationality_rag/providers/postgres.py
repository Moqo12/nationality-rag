"""Conversation memory, activity and answer ratings in Postgres (Supabase).

LangGraph's Postgres checkpointer stores each conversation's state. Our own tables record
when a conversation was last used, so it can be deleted after the retention period, and the
ratings people give answers. Row level security is turned on for every table, with no
policies, so Supabase's public API can't read them; the server connects as the owner.
"""

from __future__ import annotations

from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.checkpoint.serde.base import SerializerProtocol
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

_TABLES_SQL = """
CREATE TABLE IF NOT EXISTS conversations (
    conversation_id TEXT PRIMARY KEY,
    last_active     TIMESTAMPTZ NOT NULL DEFAULT now()
);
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

    def touch(self, conversation_id: str) -> None:
        with self._pool.connection() as conn:
            conn.execute(
                "INSERT INTO conversations (conversation_id) VALUES (%s) "
                "ON CONFLICT (conversation_id) DO UPDATE SET last_active = now()",
                (conversation_id,),
            )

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
            self.checkpointer.delete_thread(conversation_id)
            with self._pool.connection() as conn:
                conn.execute(
                    "DELETE FROM conversations WHERE conversation_id = %s", (conversation_id,)
                )
        return len(expired)

    def close(self) -> None:
        self._pool.close()
