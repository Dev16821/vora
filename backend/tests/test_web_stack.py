"""Integration tests for the Rust-backed web scraping stack."""

from __future__ import annotations

import http.server
import math
import socketserver
import threading
from pathlib import Path

import pytest

from backend.web_scrapping import internet_connection, scrapper, storage


class _Handler(http.server.BaseHTTPRequestHandler):
    routes: dict[str, tuple[str, bytes, int | None]] = {}

    def do_GET(self) -> None:  # noqa: N802 - http.server API
        route = self.routes.get(self.path)
        if route is None:
            self.send_response(404)
            self.end_headers()
            return
        content_type, body, declared_length = route
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header(
            "Content-Length",
            str(len(body) if declared_length is None else declared_length),
        )
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:
        pass


@pytest.fixture()
def site():
    routes: dict[str, tuple[str, bytes, int | None]] = {}
    handler = type("Handler", (_Handler,), {"routes": routes})
    server = socketserver.TCPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}", routes
    finally:
        server.shutdown()
        server.server_close()


def test_validate_url() -> None:
    assert scrapper.validate_url("https://example.com")
    assert scrapper.validate_url("http://127.0.0.1:8765/basic.html")
    assert not scrapper.validate_url("")
    assert not scrapper.validate_url("example.com")
    assert not scrapper.validate_url("ftp://example.com")
    assert not scrapper.validate_url("https://example.com/a b")
    assert not scrapper.validate_url("https://example.com:notaport")
    assert not scrapper.validate_url(None)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        scrapper.validate_url("https://[::1")


def test_fetch_clean_html_extracts_structure(site) -> None:
    base, routes = site
    routes["/page"] = (
        "text/html; charset=utf-8",
        b"""
        <html><head><title>Hello &amp; World</title></head><body>
          <h1>Main heading</h1>
          <p>First paragraph.</p>
          <p>Second <b>bold</b> paragraph.</p>
          <script>never_visible()</script>
        </body></html>
        """,
        None,
    )
    res = scrapper._fetch_clean_html(f"{base}/page")
    assert res["title"] == "Hello & World"
    assert res["headings"] == ["Main heading"]
    assert res["paragraphs"] == ["First paragraph.", "Second bold paragraph."]
    assert res["summary"] == "First paragraph. Second bold paragraph."
    assert "never_visible" not in res["text"]


def test_scrape_from_web_returns_title_and_text(site) -> None:
    base, routes = site
    routes["/doc"] = ("text/html", b"<html><head><title>Doc</title></head><body><p>Body text.</p></body></html>", None)
    res = scrapper.scrape_from_web(f"{base}/doc")
    assert res["title"] == "Doc"
    assert "Body text." in res["text"]
    assert res["final_url"].startswith(base)


def test_scrape_from_web_rejects_non_html(site) -> None:
    base, routes = site
    routes["/data"] = ("application/json", b'{"not": "html"}', None)
    with pytest.raises(ValueError, match="Expected HTML"):
        scrapper.scrape_from_web(f"{base}/data")


def test_scrape_from_web_rejects_oversized_response(site) -> None:
    base, routes = site
    routes["/big"] = ("text/html", b"<html><body>small</body></html>", scrapper.MAX_RESPONSE_BYTES + 1)
    with pytest.raises(ValueError, match="too large"):
        scrapper.scrape_from_web(f"{base}/big")


def test_scrape_from_web_rejects_password_page(site) -> None:
    base, routes = site
    routes["/login"] = ("text/html", b'<html><body><input type="password"><p>short</p></body></html>', None)
    with pytest.raises(RuntimeError, match="login/auth page"):
        scrapper.scrape_from_web(f"{base}/login")


def test_empty_and_malformed_html_are_tolerated(site) -> None:
    base, routes = site
    routes["/empty"] = ("text/html", b"", None)
    routes["/broken"] = ("text/html", b"<html><body><p>unclosed <b>tags", None)
    empty = scrapper._fetch_clean_html(f"{base}/empty")
    assert empty["title"] == ""
    assert empty["paragraphs"] == []
    broken = scrapper._fetch_clean_html(f"{base}/broken")
    assert broken["title"] == ""
    assert any("unclosed" in paragraph for paragraph in broken["paragraphs"])


def test_unicode_content_is_preserved(site) -> None:
    base, routes = site
    routes["/unicode"] = (
        "text/html; charset=utf-8",
        "<html><head><title>Café 日本語</title></head><body><p>naïve 😀</p></body></html>".encode("utf-8"),
        None,
    )
    res = scrapper._fetch_clean_html(f"{base}/unicode")
    assert res["title"] == "Café 日本語"
    assert res["paragraphs"] == ["naïve 😀"]


def test_normalize_url() -> None:
    assert storage.normalize_url("HTTPS://Example.COM:443/a/b?q=1#frag") == "https://example.com/a/b?q=1"
    assert storage.normalize_url("http://example.com:80") == "http://example.com/"
    assert storage.normalize_url("http://example.com:8080/x") == "http://example.com:8080/x"
    assert storage.normalize_url("not a url") == "not a url"
    with pytest.raises(ValueError):
        storage.normalize_url("   ")


def test_storage_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "scrapes.jsonl"
    monkeypatch.setattr(storage, "STORAGE_FILE", target)

    assert storage.get_saved_scrapes() == []
    assert storage.is_url_scraped("https://example.com/a") is False

    storage.store_scraped_data("https://example.com/a", {"title": "A"})
    storage.store_scraped_data("HTTPS://Example.com:443/a#frag", {"title": "duplicate"})

    entries = storage.get_saved_scrapes()
    assert len(entries) == 1
    assert entries[0]["url"] == "https://example.com/a"
    assert entries[0]["data"] == {"title": "A"}
    assert storage.is_url_scraped("https://example.com/a#other") is True

    storage.store_scraped_data("https://example.com/b", {"title": "B"})
    assert [entry["data"]["title"] for entry in storage.get_saved_scrapes(limit=1)] == ["B"]


def test_check_internet_connection_validates_timeout() -> None:
    for bad in (0, -1, math.inf, math.nan, True):
        with pytest.raises(ValueError):
            internet_connection.check_internet_connection(bad)
