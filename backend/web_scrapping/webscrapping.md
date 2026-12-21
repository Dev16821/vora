# Web scraping

The canonical implementation is the **Rust engine** in `backend/web_scrapping/rust/vora-scrape`
(binary `vora-scrape`). The Python modules in this directory are thin
compatibility facades that call it through `_rust.py`.

## Architecture

| Component | Responsibility |
| --- | --- |
| `backend/web_scrapping/rust/vora-scrape/src/main.rs` | JSON subprocess protocol (`--serve` worker mode) |
| `backend/web_scrapping/rust/vora-scrape/src/scrape.rs` | HTTP fetching (`reqwest`), login-page checks, HTML extraction (`scraper`) |
| `backend/web_scrapping/rust/vora-scrape/src/store.rs` | URL normalization, duplicate detection, JSONL persistence |
| `backend/web_scrapping/rust/vora-scrape/src/purl.rs` | Python-compatible URL parsing behavior |
| `backend/web_scrapping/_rust.py` | Locates the binary, validates requests, timeouts, maps errors |
| `backend/web_scrapping/scrapper.py` | `validate_url`, `scrape_from_web`, `_fetch_clean_html` |
| `backend/web_scrapping/storage.py` | `normalize_url`, `is_url_scraped`, `store_scraped_data`, `get_saved_scrapes` |
| `backend/web_scrapping/internet_connection.py` | `check_internet_connection` |
| `backend/engines/web_bridge.py` | Backend-facing API, browser launching, orchestration |

No Python code fetches, parses or stores scraped pages anymore; there is one
implementation per capability.

## Transport

One JSON request in, one JSON response out:

```json
{"op": "fetch_clean", "url": "https://example.com", "timeout": 10.0}
```

- **persistent worker (default):** a single `vora-scrape --serve` child
  exchanges one JSON object per line. It is started lazily, serialized by a
  lock, stopped on interpreter exit, and exits on stdin EOF if the parent dies.
- **one-shot:** `VORA_SCRAPER_MODE=oneshot` starts a process per request.

The persistent worker is the default because one-shot startup cost
(~22 ms per call) was measured to exceed the work itself. Set
`VORA_SCRAPER_BIN` to override the executable path.

## Build

The repository ships the built Windows binary at
`backend/web_scrapping/bin/vora-scrape.exe`. To rebuild after changing Rust
code:

```powershell
cd backend/web_scrapping/rust/vora-scrape
cargo build --release
Copy-Item target\release\vora-scrape.exe ..\..\backend\web_scrapping\bin\vora-scrape.exe -Force
```

Dependencies: `reqwest` (blocking), `scraper`, `serde`/`serde_json`,
`ego-tree`. No `tokio` is used because the engine is a blocking subprocess.

## Verify

```powershell
py -m pytest backend/tests/test_web_stack.py -q
py audit/parity_check.py          # needs: py audit/fixture_server.py
py audit/bench_rust_migration.py  # three-way benchmark
```

Recorded compatibility cases live in `audit/webstack_cases/`; benchmark
results in `audit/benchmarks/rust_migration.json`; the full migration report
in `audit/RUST_MIGRATION_REPORT.md`.

## Python compatibility API

- `backend.web_scrapping.scrapper`: `validate_url`, `scrape_from_web`,
  `_fetch_clean_html`
- `backend.web_scrapping.internet_connection`: `check_internet_connection`
- `backend.web_scrapping.storage`: `normalize_url`, `is_url_scraped`,
  `store_scraped_data`, `get_saved_scrapes`
- `backend.engines.web_bridge`: `scrape_url`, `check_connectivity`,
  `open_url`, `get_saved_scrapes`

For browser-facing and application workflows, use `web_bridge`.
