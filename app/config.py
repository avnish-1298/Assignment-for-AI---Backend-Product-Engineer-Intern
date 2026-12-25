"""Settings read from the environment. Nothing here is required to start."""
import os
from pathlib import Path

DEFAULT_DB_PATH = "data/news.db"


def db_path() -> Path:
    return Path(os.environ.get("DB_PATH", DEFAULT_DB_PATH))


def feed_api_key() -> str:
    """Sent to the feed as X-Api-Key. Without it the feed answers 401."""
    return os.environ.get("FEED_API_KEY", "")


def feed_host_alias() -> str:
    """Replaces "localhost" in feed URLs. Set when running inside Docker."""
    return os.environ.get("FEED_HOST_ALIAS", "")
