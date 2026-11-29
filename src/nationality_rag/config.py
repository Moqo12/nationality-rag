"""Central settings, loaded from the environment / .env."""

from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="NATIONALITY_RAG_", env_file=".env", extra="ignore")

    # Both GOV.UK and legislation.gov.uk ask automated clients for a descriptive
    # User-Agent with contact info, even though neither requires an API key.
    http_user_agent: str = Field(
        default="",
        description='e.g. "Your Name your@email.com" - set via .env before running ingestion',
    )

    data_dir: Path = REPO_ROOT / "data"
    sqlite_path: Path = REPO_ROOT / "data" / "nationality_rag.db"

    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str | None = None
    qdrant_collection_baseline: str = "nationality_baseline_fixed_chunks"
    qdrant_collection_main: str = "nationality_header_chunks"

    embedding_provider: str = "openai"
    llm_provider: str = "openai"
    openai_embedding_model: str = "text-embedding-3-small"
    openai_llm_model: str = "gpt-4o-mini"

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
