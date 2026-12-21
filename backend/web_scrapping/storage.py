"""JSONL storage for scraped pages, implemented by the Rust engine.

``STORAGE_FILE`` stays here because callers and tests point it at other
files; every call hands the current value to the engine.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from . import _rust

BASE_DIR = Path(__file__).resolve().parent
STORAGE_FILE = BASE_DIR / "scraped_data.json"


def normalize_url(url: str) -> str:
    """Lower-case scheme/host, drop default ports and the fragment, keep the rest."""
    return _rust.call("normalize_url", url=url)


def is_url_scraped(url: str) -> bool:
    """Check whether the URL already exists in storage."""
    return bool(
        _rust.call("is_url_scraped", url=url, storage_path=str(STORAGE_FILE))
    )


def store_scraped_data(url: str, data: Any) -> None:
    """Append a scrape record in JSON Lines format, skipping duplicates."""
    _rust.call("store", url=url, data=data, storage_path=str(STORAGE_FILE))


def get_saved_scrapes(limit: int = 50) -> list[dict[str, Any]]:
    """Read stored scrape entries, most recent last, up to ``limit``."""
    return _rust.call("get_saved", limit=int(limit), storage_path=str(STORAGE_FILE))
