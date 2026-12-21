# VORA Rust Web-Scraping Migration Report

**Date:** 2026-12-20
**Phase:** 02-rust-web-scraping (GSD phase 02)
**Backup before changes:** `.backup\20261220-134625-rust-migration`
**Scope:** web-scraping subsystem and its integration points only

---

## 1. Original Python architecture

| Module | Responsibility |
|---|---|
| `backend/web_scrapping/scrapper.py` | `validate_url`, bounded HTTP fetch with `requests`, login-page detection, HTML extraction with the stdlib `html.parser`, `_fetch_clean_html`, `scrape_from_web` |
| `backend/web_scrapping/storage.py` | URL normalization, duplicate detection, JSONL persistence (`scraped_data.json`), saved-scrape reads |
| `backend/web_scrapping/internet_connection.py` | Connectivity probe against two public endpoints |
| `backend/engines/web_bridge.py` | API-facing facade: connectivity, open URL, scrape + save, saved scrapes |
| `backend/web_scrapping/scrape_web.py` | Standalone interactive scraper (legacy, isolated) |

Execution path: Web UI / chat intent -> `POST /api/web/scrape` -> `_run_guarded`
-> `SecurityManager` -> `_handle_scrape_web` -> `web_bridge.scrape_url` ->
`scrapper._fetch_clean_html` -> `storage.store_scraped_data` -> SQLite
`website_registry` + `activity_log`.

Dependencies: `requests` (also used by `local_ai`) and the standard library.
Existing tests: `backend/tests/test_web_stack.py` (9 unit tests with mocked HTTP),
recorded compatibility cases in `audit/webstack_cases/`, fixture server in
`audit/fixture_server.py`.

## 2. New Rust architecture

```
React UI / chat
      |
      v
FastAPI  ->  SecurityManager  ->  web_bridge
                                      |
                                      v
                    backend/web_scrapping/  (thin Python facades)
                     scrapper.py  storage.py  internet_connection.py
                                      |
                                      v
                           _rust.py  (validate, timeout, map errors)
                                      |
                     JSON over stdin/stdout (persistent worker)
                                      |
                                      v
                  backend/web_scrapping/rust/vora-scrape  (vora-scrape.exe)
                     src/main.rs   protocol + --serve loop
                     src/scrape.rs reqwest fetch, scraper extraction
                     src/store.rs  JSONL storage + URL normalization
                     src/purl.rs   Python-compatible URL behavior
                     src/text.rs   Python-compatible whitespace
```

- One JSON request in, one JSON response out; no shell, no command arguments
  built from user input, no model or command execution.
- Operations: `validate_url`, `scrape`, `fetch_clean`, `check_internet`,
  `normalize_url`, `is_url_scraped`, `store`, `get_saved`.
- Transport: **persistent worker** (`vora-scrape --serve`) by default;
  one-shot mode is available with `VORA_SCRAPER_MODE=oneshot`.
- Libraries: `reqwest` (blocking), `scraper`, `serde`/`serde_json`,
  `ego-tree`. No `tokio` because the workload is blocking subprocess calls.

## 3. Files created, modified, removed

**Created**
- `backend/web_scrapping/rust/vora-scrape/`: `Cargo.toml`, `Cargo.lock`, `.gitignore`,
  `src/main.rs`, `src/scrape.rs`, `src/store.rs`, `src/purl.rs`,
  `src/text.rs`, `src/error.rs`
- `backend/web_scrapping/_rust.py` - subprocess bridge
- `backend/web_scrapping/bin/vora-scrape.exe` - shipped Windows binary
- `audit/rust_parity.py`, `audit/bench_rust_migration.py`,
  `audit/benchmarks/rust_migration.json`
- `.planning/phases/02-rust-web-scraping/02-PLAN.md`, `02-SUMMARY.md`
- `audit/RUST_MIGRATION_REPORT.md` (this file)

**Modified**
- `backend/web_scrapping/scrapper.py`, `storage.py`, `internet_connection.py`
  - Python implementations replaced by facades over the Rust engine
- `backend/web_scrapping/webscrapping.md` - architecture and build guide
- `backend/tests/test_web_stack.py` - rewritten as Rust-backed integration tests
- `backend/app/main.py` - TTL cache timestamp fixed (a slow probe could expire
  its own entry)
- `audit/parity_check.py` - network-success probes classified as
  timing-dependent
- `README.md`, `FEATURES.md`, `audit/CONSOLIDATION_REPORT.md`,
  `.planning/ROADMAP.md`, `.planning/STATE.md`

**Removed**
- The Python implementations of fetching, parsing, storage and connectivity
  inside the three facade modules (no files deleted; no duplicate remains).

## 4. Dependencies introduced and removed

**Introduced (Rust):** `reqwest` 0.12 (blocking, native-tls, gzip/brotli/deflate),
`scraper` 0.24, `serde` 1, `serde_json` 1, `ego-tree` 0.10. `Cargo.lock` resolves
176 packages. Toolchain: Rust/Cargo 1.100.1 (required to rebuild).

**Removed (Python):** none. `requests` is still required by `local_ai`; the
scraping code no longer uses `html.parser`.

## 5. Python vs Rust benchmark results

Identical inputs, local fixture server, median per call
(`audit/benchmarks/rust_migration.json`):

| Operation | Python (in-process) | Rust, one-shot | Rust, worker |
|---|---:|---:|---:|
| `validate_url` | 0.0009 ms | 22.22 ms | 0.168 ms |
| `normalize_url` | 0.0015 ms | 22.14 ms | 0.173 ms |
| `is_url_scraped` | 0.289 ms | 22.24 ms | 0.380 ms |
| `fetch_clean` (normal page) | 1.967 ms | 25.98 ms | **1.376 ms** |
| `fetch_large` (2 MB HTML) | 282.91 ms | 109.24 ms | **81.13 ms** |
| `store` | 15.92 ms | 23.81 ms | 15.53 ms |

Interpretation:
- **One-shot subprocess is not viable:** ~22 ms startup exceeds the work for
  every operation.
- The **persistent worker** wins where the work is real: 1.4x on normal fetch,
  3.5x on 2 MB HTML, and 3.8x on concurrent fetches (64 fetches: 0.14 s vs
  0.53 s Python, 0 errors).
- For trivial operations the pipe round-trip (~0.17 ms) dominates, so Python
  stays faster; the absolute difference is negligible.

## 6. Memory and CPU comparisons

| Metric | Python | Rust worker |
|---|---:|---:|
| Peak memory during fetch workload | +1.0 MB RSS (in-process) | 7.1 MB peak child RSS |
| CPU, 100 normal fetches | 0.031 s CPU / 0.166 s wall | 0.156 s CPU / 0.208 s wall |
| CPU, 2,000 URL normalizations | 0.625 s CPU / 0.484 s wall | **0.016 s CPU** / 0.482 s wall |
| Binary / dependency footprint | uses `requests` | 1.98 MB exe, 176 crates |

The Rust worker adds one lightweight child process (~7 MB) but is dramatically
more CPU-efficient for parsing and URL work. Wall time on trivial calls is
IPC-bound, which is why the worker (not one-shot) is required. On small fetches
the Python parser used less CPU in this sample while Rust was slightly faster
in wall time; large documents strongly favor Rust.

## 7. Test results

`py -m pytest backend/tests -q` -> **127 passed**.

Recorded compatibility cases (`audit/parity_check.py`, Rust-backed facades):

| Function | Exact matches | Notes |
|---|---:|---|
| `validate_url` | 223/223 | |
| `normalize_url` | 220/220 | |
| `is_url_scraped` | 213/213 | JSONL compatible |
| `scrape_from_web` | 220/220 | 2 network-dependent cases skipped |
| `check_internet_connection` | 10/10 error cases | 25 live probes are timing/network-dependent |

Error handling parity:
- non-HTML content, oversized response, login page: **identical exception type and message**
- invalid URL, unreachable host: same exception type (`RuntimeError`), library-specific detail text
- empty and malformed HTML: identical parsed results
- invalid request JSON, unknown ops, panics: mapped to structured errors, never a crash of the parent

## 8. Integration status

- **API:** `web_bridge` and all `/api/web/*` routes unchanged in shape; verified live (`POST /api/web/scrape` returned the real Example Domain title/content).
- **UI:** Web screen scraped successfully in the in-app browser with zero console errors.
- **Persistence:** JSONL registry read/write verified (round-trip test + 213 duplicate-detection cases); SQLite schema and data untouched.
- **Security:** unchanged - Python validates before invoking; Rust receives JSON only, never a command; the allowlist and confirmation gates still govern the action.
- **Lifecycle:** worker starts lazily, is serialized by a lock, stops at interpreter exit, and exits on stdin EOF if the parent dies.

## 9. Remaining limitations

- One background worker process (+~7 MB RSS) is required; one-shot mode is measured as unusable.
- The worker serializes requests with a lock; concurrency is still faster than Python overall but does not exploit multiple Rust threads.
- Sub-second connectivity probes remain timing-dependent (the Python implementation was also flaky at 100 ms on this network).
- The shipped executable is unsigned and Windows-only; rebuilding needs the Rust toolchain.
- No frontend test harness exists; UI verification is browser E2E.

## 10. Recommendation

**Keep Rust for this subsystem, do not migrate other VORA subsystems wholesale.**

- The migration preserves the API, UI, JSONL, SQLite and security behavior, and it delivers measurable wins on the dominant costs: **3.5x on large HTML parsing, 1.4x on normal fetches, 3.8x on concurrent fetches**, with much lower CPU on URL/parse work.
- The costs are a 1.98 MB binary, 176 crates, a build toolchain, and a ~7 MB worker process. Those are acceptable for the scraping engine but would not be for small pure functions.
- Orchestration, application control, SQLite and the FastAPI layer should stay Python: they are I/O- or Windows-API-bound, and IPC would dominate.
- If another subsystem is considered later, require the same evidence first: CPU-heavy work, large inputs, a persistent-worker transport, and exact compatibility tests.
