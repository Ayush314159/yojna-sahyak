"""Configuration settings for the Python agent service."""

from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class AgentSettings(BaseSettings):
    """Runtime settings loaded from environment variables with safe offline defaults."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_version: str = "0.1.0"
    llm_mode: Literal["free_api", "local"] = "free_api"
    agent_port: int = 8000
    models_config_path: Path = Path("config/models.yaml")

    postgres_url: str = "postgresql://yojana:yojana_dev_password@localhost:5432/yojana_sahayak"
    redis_url: str = "redis://localhost:6379/0"
    qdrant_url: str = "http://localhost:6333"
    qdrant_path: Path | None = None
    log_hash_salt: str = "dev-local-salt-change-me"

    # Retrieval & local CPU models (Phase 2)
    embedding_model: str = "BAAI/bge-m3"
    reranker_model: str = "BAAI/bge-reranker-v2-m3"
    enable_reranker: bool = True
    embedding_cache_dir: Path = Path("data/cache/embeddings")
    qdrant_collection: str = "scheme_chunks"
    bm25_index_path: Path = Path("data/cache/bm25_index.json")
    min_retrieval_score: float = 0.20
    min_dense_score: float = 0.35
