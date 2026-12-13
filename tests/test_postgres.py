"""Runs PostgresConversations against a real, empty Postgres database.

Skipped unless TEST_DATABASE_URL is set. Never point it at a database with real data: the
tests create and delete rows freely.
"""

import os
import uuid

import pytest

from nationality_rag.generation.graph import checkpoint_serde
from nationality_rag.providers.postgres import PostgresConversations

_URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not _URL, reason="TEST_DATABASE_URL is not set")


@pytest.fixture
def store():
    store = PostgresConversations(_URL, serde=checkpoint_serde(), retention_days=30)
    store.setup()
    store.setup()  # safe to run on every start
    yield store
    store.close()


def _user():
    return f"user-{uuid.uuid4()}"


def test_a_conversation_can_only_be_continued_by_its_owner(store):
    alice, bob = _user(), _user()
    owned, anonymous = str(uuid.uuid4()), str(uuid.uuid4())
    assert store.claim(owned, alice) and store.claim(owned, alice)
    assert not store.claim(owned, bob)
    assert not store.claim(owned, None)
    assert store.claim(anonymous, None) and store.claim(anonymous, None)
    assert not store.claim(anonymous, alice)  # signing in doesn't take over a conversation


def test_history_is_listed_renamed_and_deleted_per_user(store):
    alice, bob = _user(), _user()
    conversation_id = store.create(alice)
    response = {"answer": "Yes [1].", "sources": [{"number": 1}]}
    store.record_turn(conversation_id, "First?", response, "First?")
    store.record_turn(conversation_id, "Second?", response, "Second?")
    store.record_feedback(conversation_id, "positive", "Yes [1].")

    [listed] = store.list_for(alice)
    assert (listed["conversation_id"], listed["title"]) == (conversation_id, "First?")
    assert [t["question"] for t in store.turns(alice, conversation_id)] == ["First?", "Second?"]
    assert store.turns(alice, conversation_id)[0]["response"] == response
    assert store.turns(bob, conversation_id) is None and store.list_for(bob) == []

    assert not store.rename(bob, conversation_id, "Mine") and store.rename(
        alice, conversation_id, "Mine"
    )
    assert store.get(alice, conversation_id)["title"] == "Mine"
    assert not store.delete(bob, conversation_id)
    assert store.delete(alice, conversation_id)
    assert store.get(alice, conversation_id) is None
    with store._pool.connection() as conn:
        for table in ("conversation_turns", "answer_feedback"):
            count = conn.execute(
                f"SELECT count(*) AS n FROM {table} WHERE conversation_id = %s", (conversation_id,)
            ).fetchone()["n"]
            assert count == 0, table


def test_deleting_a_user_removes_only_their_conversations(store):
    alice, bob = _user(), _user()
    for user in (alice, alice, bob):
        store.create(user)
    assert store.delete_user(alice) == 2
    assert store.list_for(alice) == [] and len(store.list_for(bob)) == 1


def test_expired_conversations_are_deleted_with_their_history(store):
    alice = _user()
    conversation_id = store.create(alice)
    store.record_turn(conversation_id, "Old?", {"answer": "x"}, "Old?")
    with store._pool.connection() as conn:
        conn.execute(
            "UPDATE conversations SET last_active = now() - interval '31 days' "
            "WHERE conversation_id = %s",
            (conversation_id,),
        )
    assert store.delete_expired() >= 1
    assert store.get(alice, conversation_id) is None
