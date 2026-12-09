from __future__ import annotations

import pathlib
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = pathlib.Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_secret: str = "dev-only-secret-change-me-32-chars-min"

    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    groq_fallback_model: str = "openai/gpt-oss-20b"

    base_url: str = "http://localhost:8000"
    database_path: str = "./data/app.db"
    upload_dir: str = "./data/uploads"

    embedding_model: str = "minishlab/potion-base-8M"
    embedding_dim: int = 256

    max_documents: int = 10
    max_pages: int = 20
    max_file_mb: int = 10

    retrieval_top_k: int = 8
    # Evidence gate: strong vector similarity always passes; weaker similarity
    # additionally needs a lexical hit. Below the floor we refuse without an LLM call.
    insufficient_threshold: float = 0.46
    strong_evidence_threshold: float = 0.55

    ask_rate_limit_per_min: int = 30
    max_question_chars: int = 500

    session_days: int = 7
    cookie_secure: bool = False
    log_level: str = "INFO"

    @property
    def db_path(self) -> pathlib.Path:
        return (PROJECT_ROOT / self.database_path).resolve()

    @property
    def upload_path(self) -> pathlib.Path:
        return (PROJECT_ROOT / self.upload_dir).resolve()

    @property
    def max_file_bytes(self) -> int:
        return self.max_file_mb * 1024 * 1024

    @property
    def llm_enabled(self) -> bool:
        return bool(self.groq_api_key.strip())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
