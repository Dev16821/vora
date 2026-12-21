"""URL validation, fetching and HTML cleaning.

The implementation is the Rust engine in ``backend/web_scrapping/rust/vora-scrape``, invoked
through ``_rust``. This module keeps the Python API VORA imports.
"""

from __future__ import annotations

from typing import Any

from . import _rust

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; VoraScraper/0.1)"}
AUTH_HOST_HINTS = ("accounts.google.com", "login.microsoftonline.com")
AUTH_PATH_SEGMENTS = {"signin", "login", "auth", "oauth"}
ALLOWED_CONTENT_TYPES = {"text/html", "application/xhtml+xml"}
MAX_RESPONSE_BYTES = 5 * 1024 * 1024


def validate_url(url: str) -> bool:
    """Return True for an absolute http(s) URL with a host and a valid port."""
    if not isinstance(url, str):
        return False
    return bool(_rust.call("validate_url", url=url))


def scrape_from_web(url: str) -> dict[str, Any]:
    """Fetch a page and return its final URL, title and plain text."""
    return _rust.call("scrape", _timeout=60, url=url)


def _fetch_clean_html(url: str, timeout: float = 10.0) -> dict[str, Any]:
    """Fetch a page and return cleaned title, headings, paragraphs, summary and text."""
    request_timeout = float(timeout) if isinstance(timeout, (int, float)) else 10.0
    return _rust.call(
        "fetch_clean",
        _timeout=request_timeout + 10,
        url=url,
        timeout=timeout,
    )
