# Phase 02 Plan: Rust Web-Scraping Migration Experiment

## Objective

Migrate VORA's web-scraping subsystem from Python to a standalone Rust executable
invoked over a controlled subprocess boundary, benchmark both implementations on
identical inputs, and recommend whether further Rust migration is justified.

This is a controlled experiment, not a backend rewrite. The orchestrator,
application management, database architecture and frontend are out of scope.

## Current implementation (audited)

| Module | Responsibility |
|---|---|
| `backend/web_scrapping/scrapper.py` | `validate_url`, bounded HTTP fetch (`requests`), login-page detection, HTML extraction (`html.parser`), `_fetch_clean_html`, `scrape_from_web` |
| `backend/web_scrapping/storage.py` | URL normalization, duplicate detection, JSONL persistence (`scraped_data.json`), saved-scrape reads |
| `backend/web_scrapping/internet_connection.py` | Connectivity probe |
| `backend/engines/web_bridge.py` | API-facing facade: connectivity, open URL, scrape + save, saved scrapes |
| `backend/web_scrapping/scrape_web.py` | Standalone interactive scraper (legacy, isolated) |

Execution path: Web UI / chat intent -> `POST /api/web/scrape` -> `_run_guarded`
-> `SecurityManager` -> `_handle_scrape_web` -> `web_bridge.scrape_url` ->
`scrapper._fetch_clean_html` -> `storage.store_scraped_data` -> SQLite
`website_registry` + `activity_log`.

Existing verification assets: `backend/tests/test_web_stack.py` (9 tests),
`audit/parity_check.py` with 1,105 recorded cases in `audit/webstack_cases/`,
fixtures served by `audit/fixture_server.py`, benchmarks in `audit/benchmarks/`.

## Design

- New crate `backend/web_scrapping/rust/vora-scrape` producing `vora-scrape.exe`.
- One JSON request on stdin, one JSON response on stdout (no shell, no arguments
  built from user input, no background service).
- Ops: `validate_url`, `fetch_clean`, `scrape`, `normalize_url`,
  `is_url_scraped`, `store`, `get_saved`, `check_internet`.
- Libraries: `reqwest` (blocking), `scraper`, `serde`/`serde_json`, `url`.
  No `tokio` (blocking subprocess use case).
- Python integration module `backend/web_scrapping/_rust.py` locates the binary,
  validates inputs, enforces subprocess timeouts and maps structured errors back
  to the existing exceptions. The public Python modules stay as thin APIs.

## Migration rules

- Python behavior is the compatibility baseline until Rust passes all cases.
- Preserve API response formats, JSONL compatibility, SQLite data and security.
- Remove the Python implementation only after parity + integration tests pass.
- Keep the backup at `.backup/` before destructive edits.

## Verification

1. Parity: replay the recorded cases through the Rust binary.
2. Tests: `py -m pytest backend/tests`.
3. Benchmarks: latency, startup overhead, RAM, CPU, binary footprint,
   concurrent requests, error handling (identical inputs).
4. Live API + UI smoke test.

## Out of scope

Orchestrator, application management, database architecture, frontend rewrite,
any other subsystem.
