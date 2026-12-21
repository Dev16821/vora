"""Web bridge engine integrating backend/web_scrapping/ for VORA.

Provides explicit, on-demand connectivity checks, browser URL opening,
HTML scraping/cleaning (title, headings, paragraphs), and local JSONL storage.
Everything is implemented in Python under backend/web_scrapping/.
"""

from __future__ import annotations

import webbrowser
from typing import Any

from backend.web_scrapping import internet_connection, scrapper, storage


def check_connectivity(timeout: float = 3.0) -> dict[str, Any]:
    """Check whether internet connectivity is available."""
    try:
        online = bool(internet_connection.check_internet_connection(timeout=timeout))
        return {"online": online}
    except ValueError as exc:
        return {"online": False, "error": str(exc)}


def open_url(url: str) -> dict[str, Any]:
    """Validate and open an HTTP/HTTPS URL in the default browser."""
    if not isinstance(url, str) or not scrapper.validate_url(url.strip()):
        raise ValueError("Invalid URL provided. Only http:// and https:// URLs are allowed.")
    clean_url = url.strip()
    opened = bool(webbrowser.open(clean_url))
    return {"ok": opened, "url": clean_url}


def _fetch_clean_html(url: str, timeout: float = 10.0) -> dict[str, Any]:
    return scrapper._fetch_clean_html(url, timeout)


def scrape_url(url: str, save: bool = True, timeout: float = 10.0) -> dict[str, Any]:
    """Explicitly scrape a webpage, clean its HTML, and optionally save locally."""
    if not isinstance(url, str) or not scrapper.validate_url(url.strip()):
        raise ValueError("Invalid URL provided. Only http:// and https:// URLs are allowed.")
    clean_url = url.strip()

    try:
        parsed_data = _fetch_clean_html(clean_url, timeout)
    except (ValueError, RuntimeError) as exc:
        return {
            "ok": False,
            "url": clean_url,
            "title": "",
            "headings": [],
            "paragraphs": [],
            "summary": "",
            "saved_path": None,
            "error": str(exc),
        }

    saved_path: str | None = None
    if save:
        storage_payload = {
            "final_url": parsed_data["final_url"],
            "title": parsed_data["title"],
            "headings": parsed_data["headings"],
            "paragraphs": parsed_data["paragraphs"],
            "summary": parsed_data["summary"],
        }
        storage.store_scraped_data(parsed_data["final_url"], storage_payload)
        saved_path = str(storage.STORAGE_FILE)

    return {
        "ok": True,
        "url": parsed_data["final_url"],
        "title": parsed_data["title"],
        "headings": parsed_data["headings"],
        "paragraphs": parsed_data["paragraphs"],
        "summary": parsed_data["summary"],
        "saved_path": saved_path,
    }


def get_saved_scrapes(limit: int = 50) -> list[dict[str, Any]]:
    """Read locally stored scrape entries from backend/web_scrapping/scraped_data.json."""
    return storage.get_saved_scrapes(limit)
