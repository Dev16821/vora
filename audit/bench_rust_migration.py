"""Benchmark Python vs Rust web-scraping on identical inputs.

Runs while the Python implementation is still in place (pre-migration):
    py audit/bench_rust_migration.py

Compares:
  - python            (in-process modules)
  - rust-oneshot      (one process per request)
  - rust-persistent   (--serve worker, JSON lines)

Writes audit/benchmarks/rust_migration.json and prints a table.
"""

from __future__ import annotations

import http.server
import json
import os
import socketserver
import statistics
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import psutil  # noqa: E402

from backend.web_scrapping import _rust, scrapper, storage  # noqa: E402

FIXTURES = ROOT / "audit" / "fixtures"
CASES = ROOT / "audit" / "webstack_cases"


# ---------------------------------------------------------------------------
# Local fixture server (normal pages, large page, oversize page, JSON, empty)
# ---------------------------------------------------------------------------


def _large_html() -> bytes:
    rows = "".join(
        f"<h2>Section {i}</h2><p>Paragraph {i} with some words to extract. "
        f"Unicode café 日本語 and <b>bold</b> text.</p>"
        for i in range(12000)
    )
    return f"<html><head><title>Large Page</title></head><body>{rows}</body></html>".encode()


class Handler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(FIXTURES), **kwargs)

    def do_GET(self):
        if self.path == "/large.html":
            body = _large_html()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/huge.html":
            body = b"<html><body>" + b"<p>chunk</p>" * 600_000 + b"</body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/data.json":
            body = b'{"not": "html"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/empty.html":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        super().do_GET()

    def log_message(self, *args):
        pass


def start_server() -> tuple[socketserver.TCPServer, int]:
    server = socketserver.TCPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, server.server_address[1]


# ---------------------------------------------------------------------------
# Timing helpers
# ---------------------------------------------------------------------------


def measure(fn, iterations: int, warmup: int = 2) -> dict:
    for _ in range(warmup):
        fn()
    samples = []
    for _ in range(iterations):
        started = time.perf_counter()
        fn()
        samples.append(time.perf_counter() - started)
    samples.sort()
    return {
        "n": iterations,
        "median_ms": round(statistics.median(samples) * 1000, 4),
        "p95_ms": round(samples[min(len(samples) - 1, int(len(samples) * 0.95))] * 1000, 4),
    }


class MemorySampler:
    """Samples the RSS of vora-scrape child processes while a benchmark runs."""

    def __init__(self) -> None:
        self.peak_bytes = 0
        self.samples = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        parent = psutil.Process()
        while not self._stop.is_set():
            try:
                for child in parent.children(recursive=True):
                    try:
                        info = child.memory_info()
                    except psutil.Error:
                        continue
                    self.peak_bytes = max(self.peak_bytes, info.rss)
                    self.samples += 1
            except psutil.Error:
                pass
            time.sleep(0.002)

    def __enter__(self) -> "MemorySampler":
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._stop.set()
        self._thread.join(1)

    @property
    def peak_mb(self) -> float:
        return round(self.peak_bytes / (1024 * 1024), 1)


def main() -> int:
    server, port = start_server()
    base = f"http://127.0.0.1:{port}"

    urls: list[str] = []
    for crate in ("scrapper-rs", "storage-rs"):
        path = CASES / crate / "cases.jsonl"
        for line in path.read_text(encoding="utf-8").splitlines():
            case = json.loads(line)
            if case["fn"] in ("validate_url", "normalize_url") and case.get("args"):
                arg = case["args"][0]
                if isinstance(arg, str) and len(arg) < 200:
                    urls.append(arg)
    urls = urls[:400] or ["https://example.com"]

    pages = [f"{base}/{name}" for name in ("basic.html", "article.html", "weird.html", "malformed.html", "empty.html")]
    large_page = f"{base}/large.html"

    storage_file = Path(tempfile.mkdtemp()) / "scrapes.jsonl"
    storage_file.write_text(
        (ROOT / "backend" / "web_scrapping" / "scraped_data.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    store_counter = {"n": 0}

    def python_impl():
        return {
            "validate_url": lambda i: scrapper.validate_url(urls[i % len(urls)]),
            "normalize_url": lambda i: storage.normalize_url(urls[i % len(urls)]),
            "is_url_scraped": lambda i: storage.is_url_scraped(urls[i % len(urls)]),
            "fetch_clean": lambda i: scrapper._fetch_clean_html(pages[i % len(pages)], 5.0),
            "fetch_large": lambda i: scrapper._fetch_clean_html(large_page, 10.0),
            "store": lambda i: storage.store_scraped_data(f"https://bench.example/{store_counter['n']}", {"n": store_counter.__setitem__("n", store_counter["n"] + 1)}, ),
        }

    def rust_impl(mode: str):
        return {
            "validate_url": lambda i: _rust.call("validate_url", _mode=mode, url=urls[i % len(urls)]),
            "normalize_url": lambda i: _rust.call("normalize_url", _mode=mode, url=urls[i % len(urls)]),
            "is_url_scraped": lambda i: _rust.call("is_url_scraped", _mode=mode, url=urls[i % len(urls)], storage_path=str(storage_file)),
            "fetch_clean": lambda i: _rust.call("fetch_clean", _mode=mode, url=pages[i % len(pages)], timeout=5.0),
            "fetch_large": lambda i: _rust.call("fetch_clean", _mode=mode, url=large_page, timeout=10.0),
            "store": lambda i: _rust.call("store", _mode=mode, url=f"https://bench.example/{store_counter['n']}", data={"n": store_counter.__setitem__("n", store_counter["n"] + 1)}, storage_path=str(storage_file)),
        }

    implementations = {
        "python": (python_impl(), {"validate_url": 300, "normalize_url": 300, "is_url_scraped": 100, "fetch_clean": 30, "fetch_large": 10, "store": 100}),
        "rust-oneshot": (rust_impl("oneshot"), {"validate_url": 80, "normalize_url": 80, "is_url_scraped": 40, "fetch_clean": 20, "fetch_large": 8, "store": 40}),
        "rust-persistent": (rust_impl("persistent"), {"validate_url": 800, "normalize_url": 800, "is_url_scraped": 200, "fetch_clean": 80, "fetch_large": 20, "store": 200}),
    }

    results: dict = {"operations": {}, "concurrency": {}, "errors": {}, "memory": {}}

    for name, (ops, counts) in implementations.items():
        table = {}
        for op, fn in ops.items():
            table[op] = measure(lambda f=fn: f(0), counts[op])
        results["operations"][name] = table

    # Peak memory while the fetch workload runs.
    for name, (ops, counts) in implementations.items():
        if name == "python":
            process = psutil.Process()
            before = process.memory_info().rss
            for _ in range(10):
                ops["fetch_clean"](0)
            results["memory"][name] = {"rss_delta_mb": round((process.memory_info().rss - before) / (1024 * 1024), 1)}
            continue
        with MemorySampler() as sampler:
            for _ in range(20):
                ops["fetch_clean"](0)
        results["memory"][name] = {"peak_child_mb": sampler.peak_mb, "samples": sampler.samples}

    # Concurrency: 8 workers x 8 fetches.
    for name, (ops, _counts) in implementations.items():
        started = time.perf_counter()
        errors = 0
        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = [pool.submit(ops["fetch_clean"], i) for i in range(64)]
            for future in futures:
                try:
                    future.result()
                except Exception:  # noqa: BLE001 - count failures
                    errors += 1
        results["concurrency"][name] = {
            "wall_s": round(time.perf_counter() - started, 2),
            "errors": errors,
        }

    # Error and edge-case parity.
    error_cases = [
        ("invalid URL", lambda: scrapper._fetch_clean_html("not a url"), lambda: _rust.call("fetch_clean", _mode="persistent", url="not a url")),
        ("unreachable host", lambda: scrapper._fetch_clean_html("http://127.0.0.1:1/", 2.0), lambda: _rust.call("fetch_clean", _mode="persistent", url="http://127.0.0.1:1/", timeout=2.0)),
        ("non-HTML content", lambda: scrapper._fetch_clean_html(f"{base}/data.json"), lambda: _rust.call("fetch_clean", _mode="persistent", url=f"{base}/data.json")),
        ("oversized response", lambda: scrapper._fetch_clean_html(f"{base}/huge.html"), lambda: _rust.call("fetch_clean", _mode="persistent", url=f"{base}/huge.html")),
        ("login page", lambda: scrapper._fetch_clean_html(f"{base}/login/index.html"), lambda: _rust.call("fetch_clean", _mode="persistent", url=f"{base}/login/index.html")),
        ("empty HTML", lambda: scrapper._fetch_clean_html(f"{base}/empty.html"), lambda: _rust.call("fetch_clean", _mode="persistent", url=f"{base}/empty.html")),
        ("malformed HTML", lambda: scrapper._fetch_clean_html(f"{base}/malformed.html"), lambda: _rust.call("fetch_clean", _mode="persistent", url=f"{base}/malformed.html")),
    ]
    for label, py_call, rs_call in error_cases:
        row = {}
        for impl, call in (("python", py_call), ("rust", rs_call)):
            try:
                value = call()
                row[impl] = {"ok": True, "title": value.get("title") if isinstance(value, dict) else None}
            except Exception as exc:  # noqa: BLE001 - compare real errors
                row[impl] = {"error": f"{type(exc).__name__}: {exc}"}
        results["errors"][label] = row

    exe = _rust.binary_path()
    results["footprint"] = {
        "rust_binary_mb": round(exe.stat().st_size / (1024 * 1024), 2),
        "rust_cargo_packages": sum(1 for line in (ROOT / "backend" / "web_scrapping" / "rust" / "vora-scrape" / "Cargo.lock").read_text(encoding="utf-8").splitlines() if line.startswith("name = ")),
        "python_extra_packages": "requests (already required by local_ai)",
    }

    server.shutdown()
    _rust.shutdown_worker()

    out = ROOT / "audit" / "benchmarks" / "rust_migration.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")

    ops = ["validate_url", "normalize_url", "is_url_scraped", "fetch_clean", "fetch_large", "store"]
    print(f"{'operation':<18} {'python ms':>10} {'rust one-shot':>15} {'rust worker':>13}")
    for op in ops:
        row = [results["operations"][name][op]["median_ms"] for name in implementations]
        print(f"{op:<18} {row[0]:>10.4f} {row[1]:>15.4f} {row[2]:>13.4f}")
    print("\nmemory:", json.dumps(results["memory"]))
    print("concurrency:", json.dumps(results["concurrency"]))
    print("footprint:", json.dumps(results["footprint"]))
    print("\nerror parity:")
    for label, row in results["errors"].items():
        print(f"  {label:<18} python={row['python']} rust={row['rust']}")
    print(f"\nwritten: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
