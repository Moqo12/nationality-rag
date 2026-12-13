"""The one place that turns settings into concrete implementations."""

from __future__ import annotations

from google import genai
from qdrant_client import QdrantClient

from nationality_rag.api.auth import SupabaseAuth
from nationality_rag.config import settings
from nationality_rag.core.ports import LLM, Embedder, VectorStore
from nationality_rag.generation.graph import GraphAgent, checkpoint_serde
from nationality_rag.providers.gemini import GeminiEmbedder, GeminiLLM
from nationality_rag.providers.postgres import PostgresConversations
from nationality_rag.providers.qdrant import QdrantStore


def _gemini_client() -> genai.Client:
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is not set - add it to .env")
    return genai.Client(api_key=settings.gemini_api_key.get_secret_value())


def build_embedder() -> Embedder:
    if settings.embedding_provider != "gemini":
        raise ValueError(f"unknown embedding provider: {settings.embedding_provider}")
    return GeminiEmbedder(
        _gemini_client(), settings.gemini_embedding_model, settings.gemini_embedding_dimensions
    )


def build_llm() -> LLM:
    if settings.llm_provider != "gemini":
        raise ValueError(f"unknown LLM provider: {settings.llm_provider}")
    return GeminiLLM(_gemini_client(), settings.gemini_llm_model)


def build_vector_store() -> VectorStore:
    key = settings.qdrant_api_key
    client = QdrantClient(url=settings.qdrant_url, api_key=key.get_secret_value() if key else None)
    return QdrantStore(
        client, settings.qdrant_collection_main, settings.gemini_embedding_dimensions
    )


def build_conversations() -> PostgresConversations | None:
    """Conversation storage in Supabase, or None to keep conversations in memory only."""
    if not settings.database_url:
        return None
    conversations = PostgresConversations(
        settings.database_url.get_secret_value(),
        serde=checkpoint_serde(),
        retention_days=settings.conversation_retention_days,
    )
    conversations.setup()
    return conversations


def build_auth() -> SupabaseAuth | None:
    """Sign-in, or None when it isn't set up. It needs the database to keep history in."""
    if not (settings.supabase_url and settings.supabase_publishable_key and settings.database_url):
        return None
    secret = settings.supabase_secret_key
    return SupabaseAuth(
        settings.supabase_url,
        settings.supabase_publishable_key,
        secret.get_secret_value() if secret else None,
    )


def build_agent(conversations: PostgresConversations | None = None) -> GraphAgent:
    return GraphAgent(
        build_embedder(),
        build_vector_store(),
        build_llm(),
        min_relevance=settings.min_relevance,
        checkpointer=conversations.checkpointer if conversations else None,
    )
