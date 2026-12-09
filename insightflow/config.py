"""Configuration settings and environment loading for InsightFlow."""

import os
import time
from pathlib import Path
from typing import Any, Callable, TypeVar
from dotenv import load_dotenv

# Load .env file from project root if it exists
PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(dotenv_path=PROJECT_ROOT / ".env")

# API Configuration
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
GEMINI_EMBEDDING_MODEL: str = os.getenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")

# Paths
DATABASE_PATH: Path = PROJECT_ROOT / os.getenv("DATABASE_PATH", "insightflow.db")
DATA_DIR: Path = PROJECT_ROOT / os.getenv("DATA_DIR", "data")
DOCS_CORPUS_DIR: Path = PROJECT_ROOT / os.getenv("DOCS_CORPUS_DIR", "docs_corpus")
EMBEDDINGS_CACHE_DIR: Path = PROJECT_ROOT / "insightflow" / "embeddings_cache"
EMBEDDINGS_CACHE_FILE: Path = EMBEDDINGS_CACHE_DIR / "chunks_embeddings.npz"

# Safety and limits
SQL_ROW_LIMIT: int = int(os.getenv("SQL_ROW_LIMIT", "50"))
SQL_TIMEOUT_SECONDS: float = float(os.getenv("SQL_TIMEOUT_SECONDS", "5.0"))
MAX_RETRIES: int = int(os.getenv("MAX_RETRIES", "3"))
RETRY_INITIAL_DELAY_SECONDS: float = float(os.getenv("RETRY_INITIAL_DELAY_SECONDS", "1.0"))

T = TypeVar("T")


def retry_with_backoff(
    func: Callable[..., T],
    max_retries: int = MAX_RETRIES,
    initial_delay: float = RETRY_INITIAL_DELAY_SECONDS,
    *args: Any,
    **kwargs: Any,
) -> T:
    """Execute a callable with exponential backoff on transient errors (e.g. rate limits)."""
    delay = initial_delay
    last_error: Exception | None = None
    for attempt in range(max_retries):
        try:
            return func(*args, **kwargs)
        except Exception as e:
            last_error = e
            # Check for typical rate limit or server error messages
            err_str = str(e).lower()
            if "429" in err_str or "resourceexhausted" in err_str or "rate limit" in err_str or attempt < max_retries - 1:
                time.sleep(delay)
                delay *= 2
            else:
                raise e
    if last_error:
        raise last_error
    raise RuntimeError("Unexpected retry loop termination")
