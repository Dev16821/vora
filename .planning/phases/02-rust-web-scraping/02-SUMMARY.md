---
phase: 02-rust-web-scraping
plan: 01
subsystem: web-scraping
tags: [rust, python, subprocess, benchmarking, parity]

# Dependency graph
requires:
  - "web-scraping subsystem (Python implementation)"
provides:
  - "Canonical Rust engine for URL validation, HTTP fetching, HTML extraction, JSONL storage and connectivity"
  - "JSON subprocess protocol with persistent-worker transport"
  - "Recorded-case parity harness and three-way benchmark (Python / Rust one-shot / Rust worker)"
affects: [backend, audit, docs, planning]

# Tech tracking
tech-stack:
  added:
    - "Rust 1.100.1 / Cargo 1.100.1"
    - "reqwest 0.12 (blocking), scraper 0.24, serde 1, serde_json 1, ego-tree 0.10"
  patterns:
    - "One JSON request/response over stdin/stdout; --serve worker amortizes process startup"
    - "Python facades validate input, enforce timeouts and map structured errors to existing exceptions"
    - "Prebuilt Windows binary shipped at backend/web_scrapping/bin/vora-scrape.exe"

key-files:
  created:
    - backend/web_scrapping/rust/vora-scrape/Cargo.toml
    - backend/web_scrapping/rust/vora-scrape/src/main.rs
    - backend/web_scrapping/rust/vora-scrape/src/scrape.rs
    - backend/web_scrapping/rust/vora-scrape/src/store.rs
    - backend/web_scrapping/rust/vora-scrape/src/purl.rs
    - backend/web_scrapping/rust/vora-scrape/src/text.rs
    - backend/web_scrapping/rust/vora-scrape/src/error.rs
    - backend/web_scrapping/_rust.py
    - backend/web_scrapping/bin/vora-scrape.exe
    - audit/bench_rust_migration.py
    - audit/rust_parity.py
    - audit/RUST_MIGRATION_REPORT.md
  modified:
    - backend/web_scrapping/scrapper.py
    - backend/web_scrapping/storage.py
    - backend/web_scrapping/internet_connection.py
    - backend/web_scrapping/webscrapping.md
    - backend/tests/test_web_stack.py
    - backend/app/main.py
    - audit/parity_check.py
    - README.md
    - FEATURES.md
    - .planning/ROADMAP.md
    - .planning/STATE.md
  removed: []

key-decisions:
  - "Persistent worker is the default transport: measured one-shot startup (~22 ms) exceeds the work for every operation."
  - "Rust is canonical for the whole web stack; Python keeps only API facades, validation and error mapping."
  - "No tokio: the engine serves blocking subprocess calls."
  - "Do not migrate other subsystems: orchestration, app control and SQLite are I/O-bound and already appropriate in Python."

requirements-completed: [behavior-preservation, benchmarked-decision, single-implementation]

# Metrics
duration: ~1 session
completed: 2026-12-20
---

# Phase 02: Rust Web-Scraping Migration Summary

**Rust is now the canonical web-scraping engine, reached over a JSON subprocess boundary with a persistent worker; it preserves every recorded behavior and is 1.4x-3.5x faster on the workloads that matter, while one-shot subprocess mode was measured and rejected.**

## Performance

- `fetch_clean`: 1.97 ms (Python) -> 1.38 ms (Rust worker)
- 2 MB HTML: 282.9 ms -> 81.1 ms (3.5x)
- 64 concurrent fetches: 0.53 s -> 0.14 s (3.8x), 0 errors
- One-shot Rust: ~22 ms startup per call -> not viable
- Memory: Rust worker peaks at 7.1 MB child RSS
- CPU: 2,000 normalizations 0.625 s -> 0.016 s CPU

## Accomplishments

- Built `backend/web_scrapping/rust/vora-scrape` with `reqwest`, `scraper`, `serde` and Python-compatible URL/text helpers; no `tokio`.
- Proved exact parity against the recorded cases: 223/223 `validate_url`, 220/220 `normalize_url`, 213/213 `is_url_scraped`, 220/220 `scrape_from_web`, 10/10 connectivity error cases.
- Added the persistent worker transport after benchmarking showed process startup dominated one-shot calls.
- Replaced the Python implementations with facades; no duplicate implementation remains.
- Rewrote `test_web_stack.py` as Rust-backed integration tests (11 tests, real local HTTP fixtures).
- Verified the live API and the Web screen in the browser with zero console errors.
- Fixed a TTL-cache bug found under load: entry timestamps are now recorded after the probe finishes.

## Task Commits

Not applicable - the project is not a git repository; no commits were made.

## Decisions Made

- Rust is canonical only for the web-scraping subsystem; the rest of VORA stays Python.
- The worker is an app-managed child process, not a standalone service; it exits on stdin EOF if the parent dies.
- One-shot mode remains available for debugging but is not the default.
- Python keeps the public API and input validation; no scraping logic remains in Python.

## Deviations from Plan

- The plan preferred a one-shot subprocess; measurement showed it was slower than Python, so the persistent worker was added as the "another lightweight interface" allowed by the objective.

## Issues Encountered

- Sub-second connectivity probes are timing-dependent; the Python implementation also returned inconsistent results at 100 ms on this network. Classified as timing-dependent in the parity harness.

## Verification Results

- `py -m pytest backend/tests -q` -> 127 passed
- `py audit/parity_check.py` -> 0 mismatches
- Browser Web screen scrape -> real content, 0 console errors
- `POST /api/web/scrape` -> 200 with real Example Domain data

## Known Stubs

None.

## Next Phase Readiness

The remaining Milestone 1 debt is the Phase 01 UAT re-verification. No further Rust migration is recommended without the same evidence standard.

Full report: `audit/RUST_MIGRATION_REPORT.md`.
