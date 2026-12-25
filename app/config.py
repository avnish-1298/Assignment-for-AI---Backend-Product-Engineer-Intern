"""Settings read from the environment. Nothing here is required to start."""
import os
from pathlib import Path

DEFAULT_DB_PATH = "data/news.db"


def db_path() -> Path:
    return Path(os.environ.get("DB_PATH", DEFAULT_DB_PATH))
