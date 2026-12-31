"""Central settings, loaded from the environment / .env."""

from __future__ import annotations

from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="NATIONALITY_RAG_", env_file=REPO_ROOT / ".env", extra="ignore"
    )

    # Both GOV.UK and legislation.gov.uk ask automated clients for a descriptive
    # User-Agent with contact info, even though neither requires an API key.
    http_user_agent: str = Field(
        default="",
        description='e.g. "Your Name your@email.com" - set via .env before running ingestion',
    )

    data_dir: Path = REPO_ROOT / "data"
    sqlite_path: Path = REPO_ROOT / "data" / "nationality_rag.db"

    # Supabase Postgres connection string. Ingestion still writes to sqlite_path for now.
    database_url: SecretStr | None = None
    # Supabase Auth, for optional sign-in. The publishable key is sent to browsers; the
    # secret key stays on the server and is only used to delete an account. Sign-in is
    # offered only when the URL, the publishable key and database_url are all set.
    supabase_url: str | None = None
    supabase_publishable_key: str | None = None
    supabase_secret_key: SecretStr | None = None

    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: SecretStr | None = None
    qdrant_collection_baseline: str = "nationality_baseline_fixed_chunks"
    qdrant_collection_main: str = "nationality_header_chunks"

    embedding_provider: str = "gemini"
    llm_provider: str = "gemini"
    # Read from GEMINI_API_KEY, without the NATIONALITY_RAG_ prefix.
    gemini_api_key: SecretStr | None = Field(default=None, validation_alias="GEMINI_API_KEY")
    gemini_embedding_model: str = "gemini-embedding-2"
    gemini_embedding_dimensions: int = 3072  # Qdrant collections must use the same size
    # Chosen for its free-tier daily limit while developing and evaluating.
    gemini_llm_model: str = "gemini-3.5-flash-lite"

    # Langfuse tracing, on only when both keys are set. These three use Langfuse's own
    # variable names, so its setup snippet can be pasted in as is.
    langfuse_public_key: str | None = Field(default=None, validation_alias="LANGFUSE_PUBLIC_KEY")
    langfuse_secret_key: SecretStr | None = Field(
        default=None, validation_alias="LANGFUSE_SECRET_KEY"
    )
    langfuse_base_url: str = Field(
        default="https://cloud.langfuse.com", validation_alias="LANGFUSE_BASE_URL"
    )
    # Also send questions, prompts and answers. Off by default: deleting a conversation or
    # an account here does not delete anything from Langfuse.
    langfuse_capture_text: bool = False
    # Keeps local runs apart from the live site in Langfuse.
    langfuse_environment: str = "development"

    # Shown in the web UI; update when you re-run ingestion and index.
    sources_last_checked: str = "13 December 2026"
    # Protects the free-tier model quota on a public deployment.
    api_questions_per_minute: int = 6  # per visitor
    # Number of proxies in front of the server that append to X-Forwarded-For; 0 when the
    # server is reached directly. Set to 1 behind a host's load balancer.
    trusted_proxy_hops: int = 0
    # Search results scoring below this are ignored, so unrelated questions are refused
    # without a model call. Set from measured scores: on-topic questions scored 0.646 or
    # more, unrelated ones mostly 0.50-0.63.
    min_relevance: float = 0.60
    # Conversations and answer ratings are deleted after this many days without use.
    conversation_retention_days: int = 30
    api_questions_per_day: int = 200  # all visitors

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def markdown_dir(self) -> Path:
        return self.data_dir / "markdown"

    @property
    def eval_dir(self) -> Path:
        return self.data_dir / "eval"


settings = Settings()
