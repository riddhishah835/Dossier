"""
config.py

Centralized configuration using Pydantic Settings.
All environment variables defined here with validation and defaults.
"""

from pydantic_settings import BaseSettings
from pydantic import Field
from typing import List
import os


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # API
    api_host: str = Field(default="127.0.0.1", alias="API_HOST")
    api_port: int = Field(default=8000, alias="API_PORT")
    api_reload: bool = Field(default=False, alias="API_RELOAD")

    # CORS
    cors_origins: List[str] = Field(
        default=["http://localhost:5173", "http://localhost:3000"],
        alias="CORS_ORIGINS"
    )
    # Unpacked extensions get a different ID on each machine, so match any.
    cors_origin_regex: str = Field(
        default=r"chrome-extension://[a-p]{32}", alias="CORS_ORIGIN_REGEX"
    )

    # Shared key clients send in the X-Access-Key header. Empty turns the check
    # off, which run.py only allows when listening on this computer alone.
    access_key: str = Field(default="", alias="DOSSIER_ACCESS_KEY")

    # Database
    db_path: str = Field(default="./app.db", alias="DB_PATH")
    chroma_path: str = Field(default="./chroma_db", alias="CHROMA_PATH")
    collection_name: str = Field(default="pdf_documents", alias="COLLECTION_NAME")

    # Embeddings
    embedding_model: str = Field(default="all-MiniLM-L6-v2", alias="EMBEDDING_MODEL")

    # LLM (Gemini)
    gemini_api_key: str = Field(default="", alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-2.5-flash", alias="GEMINI_MODEL")
    llm_max_retries: int = Field(default=3, alias="LLM_MAX_RETRIES")
    llm_timeout: int = Field(default=60, alias="LLM_TIMEOUT")

    # Contract brief
    brief_max_chars: int = Field(default=600_000, alias="BRIEF_MAX_CHARS")
    brief_timeout: int = Field(default=180, alias="BRIEF_TIMEOUT")

    # Private mode: answer with an Ollama model on this computer, never Gemini
    private_mode: bool = Field(default=False, alias="PRIVATE_MODE")
    local_llm_url: str = Field(default="http://localhost:11434", alias="LOCAL_LLM_URL")
    local_llm_model: str = Field(default="gemma3:4b", alias="LOCAL_LLM_MODEL")
    local_llm_context: int = Field(default=8192, alias="LOCAL_LLM_CONTEXT")  # tokens
    local_llm_timeout: int = Field(default=300, alias="LOCAL_LLM_TIMEOUT")  # seconds

    # Chunking
    chunk_size: int = Field(default=512, alias="CHUNK_SIZE")
    chunk_overlap: int = Field(default=50, alias="CHUNK_OVERLAP")

    # Retrieval
    default_n_results: int = Field(default=5, alias="DEFAULT_N_RESULTS")
    max_n_results: int = Field(default=20, alias="MAX_N_RESULTS")

    # Logging
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    log_format: str = Field(default="json", alias="LOG_FORMAT")  # json or console

    # File upload
    upload_dir: str = Field(default="./data", alias="UPLOAD_DIR")
    max_file_size_mb: int = Field(default=50, alias="MAX_FILE_SIZE_MB")

    # Scanned pages take a few seconds each, so cap how many one upload can hold
    ocr_max_pages: int = Field(default=50, alias="OCR_MAX_PAGES")

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = False


# Global settings instance
settings = Settings()


def get_cors_origins() -> List[str]:
    """Parse CORS origins from environment or use defaults."""
    origins_str = os.getenv("CORS_ORIGINS", "")
    if origins_str:
        return [o.strip() for o in origins_str.split(",") if o.strip()]
    return settings.cors_origins