"""Benchmark the Rust extensions against the pure-Python web stack.

Usage (from the repository root, fixture server running for fetch tests):
    py audit/bench_webstack.py rust
    py audit/bench_webstack.py python

Prints import cost, RSS and per-operation timings as JSON.
"""

from __future__ import annotations

import json
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def rss_mb() -> float:
    import psutil

    return round(psutil.Process().memory_info().rss / (1024 * 1024), 1)


def timed(fn, iterations: int) -> dict:
    samples = []
    for _ in range(max(3, iterations // 100)):
        start = time.perf_counter()
        for _ in range(min(100, iterations)):
            fn()
        samples.append((time.perf_counter() - start) / min(100, iterations))
    return {
        "median_us": round(statistics.median(samples) * 1e6, 2),
        "best_us": round(min(samples) * 1e6, 2),
    }


def swallow(fn):
    """Time the call including the cost of expected exceptions."""

    def call(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Exception:  # noqa: BLE001 - parity already checks the exceptions
            return None

    return call


def load(impl: str):
    if impl == "rust":
        for crate, package in (
            ("internet-connection-rs", "internet_connection_rs"),
            ("scrapper-rs", "scrapper_rs"),
            ("storage-rs", "storage_rs"),
        ):
            sys.path.insert(0, str(ROOT / "rust" / crate / "python"))
        import internet_connection_rs as net
        import scrapper_rs as scr
        import storage_rs as sto

        return scr, sto, net
    from backend.web_scrapping import internet_connection as net
    from backend.web_scrapping import scrapper as scr
    from backend.web_scrapping import storage as sto

    return scr, sto, net


def main() -> int:
    impl = sys.argv[1] if len(sys.argv) > 1 else "python"
    before = rss_mb()
    start = time.perf_counter()
    scrapper, storage, net = load(impl)
    import_ms = round((time.perf_counter() - start) * 1000, 1)
    after = rss_mb()

    storage_file = Path(tempfile.mkdtemp()) / "scraped.json"
    storage_file.write_text(
        (ROOT / "backend" / "web_scrapping" / "scraped_data.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    if impl == "rust":
        os.environ["VORA_SCRAPED_DATA"] = str(storage_file)
    else:
        storage.STORAGE_FILE = storage_file

    scrape_inputs = [json.loads(line) for line in (ROOT / "rust" / "scrapper-rs" / "cases.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    storage_inputs = [json.loads(line) for line in (ROOT / "rust" / "storage-rs" / "cases.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]

    urls = [c["args"][0] for c in scrape_inputs if c["fn"] == "validate_url" and isinstance(c["args"][0], str)]
    norm_urls = [c["args"][0] for c in storage_inputs if c["fn"] == "normalize_url" and isinstance(c["args"][0], str) and c["args"][0].strip()]
    check_urls = ["https://example.com/page?x=1", "http://127.0.0.1:8765/basic.html", "https://test.org/a/b#frag"]

    fixtures = ["basic.html", "article.html", "weird.html", "malformed.html", "empty.html", "login/index.html"]
    fixture_urls = [f"http://127.0.0.1:8765/{name}" for name in fixtures]

    results = {
        "impl": impl,
        "import_ms": import_ms,
        "rss_before_mb": before,
        "rss_after_import_mb": after,
        "rss_delta_mb": round(after - before, 1),
        "validate_url": timed(swallow(lambda: [scrapper.validate_url(u) for u in urls]), 200),
        "normalize_url": timed(swallow(lambda: [storage.normalize_url(u) for u in norm_urls]), 200),
        "is_url_scraped": timed(swallow(lambda: [storage.is_url_scraped(u) for u in check_urls]), 20),
        "fetch_clean_html": timed(swallow(lambda: [scrapper._fetch_clean_html(u, 5.0) for u in fixture_urls]), 20),
        "check_internet_connection_local": timed(swallow(lambda: net.check_internet_connection(0.05)), 10),
    }
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
