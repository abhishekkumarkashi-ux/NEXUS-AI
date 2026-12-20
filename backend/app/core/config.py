from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_SECRET_DEFAULT = "dev-only-insecure-secret-change-in-production-nexus-ai"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_name: str = "NEXUS AI"
    app_version: str = "0.1.0"
    app_env: Literal["development", "testing", "production"] = "development"
    debug: bool = True
    log_level: str = "INFO"
    host: str = "127.0.0.1"
    port: int = 8000
    api_v1_prefix: str = "/api/v1"

    # Security
    secret_key: str = Field(
        default=_DEV_SECRET_DEFAULT,
        min_length=16,
    )
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 1440
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "app://obsidian.md",
        ]
    )

    # Privacy
    privacy_mode: Literal["local_only", "hybrid", "cloud"] = "local_only"

    # Database
    database_url: str = "sqlite+aiosqlite:///./data/nexus.db"
    database_sync_url: str = "sqlite:///./data/nexus.db"

    # Vector Store
    qdrant_mode: Literal["local", "remote", "memory"] = "local"
    qdrant_path: str = "./data/qdrant"
    qdrant_url: str = "http://127.0.0.1:6333"
    qdrant_api_key: str = ""

    # Vault
    default_vault_path: str = ""

    # LLM Provider
    llm_provider: Literal["ollama", "openai_compatible", "gemini", "none"] = "ollama"
    llm_model: str = "llama3.2"
    llm_base_url: str = "http://127.0.0.1:11434"
    llm_api_key: str = ""
    llm_timeout_seconds: int = 60

    # Embedding Provider
    embedding_provider: Literal[
        "sentence_transformers", "ollama", "openai_compatible", "local_hash"
    ] = "local_hash"
    embedding_model: str = "all-MiniLM-L6-v2"
    embedding_dimension: int = 384

    # Ingestion & Memory Defaults
    chunk_size_tokens: int = 512
    chunk_overlap_tokens: int = 64
    memory_review_days: int = 90
    rate_limit_per_minute: int = 120

    @model_validator(mode="after")
    def validate_production_secret(self) -> "Settings":
        if self.app_env == "production" and self.secret_key == _DEV_SECRET_DEFAULT:
            raise ValueError(
                "SECRET_KEY must be explicitly set to a strong secret when APP_ENV=production"
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
