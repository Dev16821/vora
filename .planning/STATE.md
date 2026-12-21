# Project State

## Project Reference

**Project:** VORA - local-first Windows AI assistant (Python/FastAPI backend, React SPA, terminal CLI)
**Core value:** Ordinary language in, correct processing path out (Python for system actions, local Ollama for questions), with execution safety.

## Current Position

**Milestone:** 1
**Phase:** 03-computer-use-engine (complete); 01-natural-language-assistant UAT pending re-verification
**Status:** Computer-use engine implemented and integrated; live WhatsApp prepare/approve/send verified. Phase 01 UAT gaps still await re-testing.
**Last activity:** 2026-12-20 - Computer-use engine completed: UIA discovery, interaction/verifier, planner/executor token split, /api/computer routes, NLU/orchestrator approval wiring, live verified WhatsApp send.

## Active Context

- Phase artifacts: `.planning/phases/01-natural-language-assistant/` (3 PLAN, 3 SUMMARY, 1 UAT `status: diagnosed`)
- Debug sessions open (diagnosed): `cli-natural-language-routing.md`, `close-app-confirmation-bypass.md`, `default-browser-reference.md`
- Consolidation report: `audit/CONSOLIDATION_REPORT.md`; feature inventory: `FEATURES.md`
- Verification: `py -m pytest backend/tests` (125 passed), `audit/parity_check.py`, `audit/e2e_check.py`

## Key Decisions

- Single authoritative UI: React SPA; PySide6 bar removed; CLI kept as headless interface.
- Web scraping is Rust (`backend/web_scrapping/rust/vora-scrape`) behind a JSON subprocess worker; Python keeps only facades and validation.
- One Ollama client (`backend/engines/local_ai.py`); Ollama service is started with the app and stopped only if VORA started it.
- `gsd-sdk` is unavailable in this environment; planning artifacts are read and written directly.

## Blockers / Concerns

- UAT gaps from Phase 01 have not been re-verified after the gap-closure plans.
- No git repository; backups live in `.backup/`.

## Pending Todos

- None captured.

## Notes

- Not a git repository; a full pre-change backup is under `.backup/`.
