# Roadmap: VORA

## Milestone 1

### Phase 1: Natural-Language Assistant

**Goal:** VORA should accept ordinary typed language in the terminal, understand what the user wants, select the correct processing path (deterministic Python action, local Ollama question, or NL intent recognition), execute permitted system operations through existing engines, and respond naturally.

**Requirements:**
- Dynamic command understanding without prefix syntax
- Hybrid intelligence: deterministic actions, local LLM, NL intent recognition
- Execution safety: no arbitrary shell from LLM, validation, confirmation, verified results
- Maintain existing CLI and backward compatibility
- Offline-first; no cloud AI

**Status:** Gap-closure plans verified (01-01..01-03); ready for execution

### Phase 2: Rust Web-Scraping Migration Experiment

**Goal:** Migrate VORA's web-scraping subsystem to a standalone Rust engine over a controlled subprocess boundary, benchmark it against the Python implementation on identical inputs, and decide whether migrating further subsystems to Rust is justified.

**Requirements:**
- Preserve URL validation, fetching, extraction, persistence, JSONL and API formats
- No duplicate implementation of migrated functionality in Python
- Validate inputs before invoking Rust; handle timeouts, crashes and malformed responses
- No arbitrary command execution, no unnecessary background services
- Real benchmarks for latency, memory, CPU, startup, footprint and concurrency

**Status:** Complete - Rust engine is canonical (persistent worker transport). See `.planning/phases/02-rust-web-scraping/02-SUMMARY.md`.

### Phase 3: Computer Use Engine

**Goal:** Reusable, UIA-based engine that lets VORA interact with real Windows applications through validated natural-language plans, with WhatsApp as the first end-to-end workflow and explicit approval before any externally visible action.

**Status:** Complete - 179 backend tests pass; live WhatsApp prepare reached the approval gate and an approved send was verified. See `.planning/phases/03-computer-use-engine/03-SUMMARY.md` and `audit/COMPUTER_USE_REPORT.md`.
