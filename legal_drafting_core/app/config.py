"""Application configuration for the legal drafting core module."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


APP_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = APP_DIR.parent


class Settings(BaseSettings):
    """Environment-driven settings for runtime behavior and integrations."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = Field(default="Legal Drafting Core", alias="APP_NAME")
    app_env: str = Field(default="local", alias="APP_ENV")
    debug: bool = Field(default=True, alias="DEBUG")
    api_prefix: str = Field(default="/api/v1", alias="API_PREFIX")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    storage_root: str = Field(default="app/storage", alias="STORAGE_ROOT")
    upload_dir_name: str = Field(default="uploads", alias="UPLOAD_DIR_NAME")
    generated_dir_name: str = Field(default="generated", alias="GENERATED_DIR_NAME")
    db_dir_name: str = Field(default="db", alias="DB_DIR_NAME")
    sqlalchemy_database_uri: str = Field(
        default="sqlite:///./app/storage/db/legal_core.db",
        alias="SQLALCHEMY_DATABASE_URI",
    )

    max_upload_files: int = Field(default=20, alias="MAX_UPLOAD_FILES")
    max_file_size_mb: int = Field(default=25, alias="MAX_FILE_SIZE_MB")
    chunk_size: int = Field(default=1200, alias="CHUNK_SIZE")
    chunk_overlap: int = Field(default=120, alias="CHUNK_OVERLAP")

    llm_provider: str = Field(default="openai_compatible", alias="LLM_PROVIDER")
    llm_api_key: str = Field(default="", alias="LLM_API_KEY")
    llm_base_url: str = Field(default="", alias="LLM_BASE_URL")
    openai_api_key: str = Field(default="", alias="OPENAI_API_KEY")
    openai_base_url: str = Field(default="https://api.openai.com/v1", alias="OPENAI_BASE_URL")
    llm_model: str = Field(default="gpt-4.1-mini", alias="LLM_MODEL")
    ollama_base_url: str = Field(default="http://localhost:11434", alias="OLLAMA_BASE_URL")
    ollama_model: str = Field(default="llama3.1", alias="OLLAMA_MODEL")
    llm_request_timeout_sec: int = Field(default=60, alias="LLM_REQUEST_TIMEOUT_SEC")

    @property
    def storage_path(self) -> Path:
        """Absolute storage root path."""
        return (PROJECT_ROOT / self.storage_root).resolve()

    @property
    def upload_path(self) -> Path:
        """Absolute upload directory path."""
        return self.storage_path / self.upload_dir_name

    @property
    def generated_path(self) -> Path:
        """Absolute generated artifacts directory path."""
        return self.storage_path / self.generated_dir_name

    @property
    def db_path(self) -> Path:
        """Absolute database directory path."""
        return self.storage_path / self.db_dir_name

    @property
    def templates_path(self) -> Path:
        """Absolute path where Jinja templates are stored."""
        return APP_DIR / "templates"

    @property
    def static_path(self) -> Path:
        """Absolute path where UI static files are stored."""
        return APP_DIR / "static"

    def ensure_directories(self) -> None:
        """Ensure local filesystem directories exist for runtime operations."""
        self.storage_path.mkdir(parents=True, exist_ok=True)
        self.upload_path.mkdir(parents=True, exist_ok=True)
        self.generated_path.mkdir(parents=True, exist_ok=True)
        self.db_path.mkdir(parents=True, exist_ok=True)
        self.templates_path.mkdir(parents=True, exist_ok=True)
        self.static_path.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a memoized settings object."""
    return Settings()  # type: ignore[call-arg]
