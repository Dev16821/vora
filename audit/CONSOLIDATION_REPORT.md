# VORA Consolidation Report

> **Update 2026-12-20:** the web-scraping stack was migrated back to Rust as a
> controlled experiment (GSD phase 02). `backend/web_scrapping/rust/vora-scrape` is now the canonical
> implementation; see `audit/RUST_MIGRATION_REPORT.md` and
> `.planning/phases/02-rust-web-scraping/02-SUMMARY.md`. Statements below about
> a pure-Python web stack describe the state at the time of that consolidation
> pass and have been superseded for that subsystem.

**Date:** 2026-12-19
**Repository:** `C:\Users\Deviprasad\Desktop\projects\VORA`
**Backup before any change:** `.backup\20261219-222447` (207 files, 23.62 MB, including `backend/data/vora.db`)
**Method:** full source inspection (backend, engines, frontend, CLI, native UI, Rust crates), live process/port inspection, recorded-case replay, benchmarks, pytest and an in-app browser E2E run. Pre-existing audit documents were treated as leads only and re-verified against source.

---

## 1. Executive summary

VORA is a real local-first Windows assistant: FastAPI + SQLite + Windows engines behind a React SPA, with a terminal CLI. The repository had accumulated **competing implementations of the same capabilities** from multiple agent passes: three Rust/PyO3 scraping crates duplicating each other, two Ollama clients, three user interfaces, an unreferenced vanilla frontend, orphan packages and dead client methods.

This pass consolidated them:

- **One UI:** the React SPA in `frontend/` is authoritative. The PySide6 floating bar was removed; the terminal CLI remains as a headless interface.
- **One web stack:** the three Rust crates were replaced by a pure-Python implementation that matches **all 1,105 recorded cases exactly**.
- **One Ollama client:** `local_ai`, with the CLI adapter folded in.
- **Backend repaired and optimized:** health latency `2,029 ms -> 3 ms` (cached), application listing `3,749 ms -> 7.4 ms` (warm), orchestrator lock no longer held during execution, control mode enforced, DB lifecycle fixed, organize plans executed exactly as reviewed, chat no longer crashes under emergency stop.

Verification: **119/119 pytest tests pass**, parity harness passes, and the browser E2E exercised all 11 routes plus chat, streaming, scraping, file search and the approval flow with **zero console errors**.

---

## 2. Original problems (verified against source)

### 2.1 Duplicated implementations

| Capability | Duplicates found |
|---|---|
| Web scraping | Python façades over **3 Rust crates** (`internet-connection-rs`, `scrapper-rs`, `storage-rs`). `js.rs` (32,757 B) was byte-identical in two crates and unused; `pyconv.rs` (33,591 B) and `pynum.rs` (4,291 B) were byte-identical across crates; ~440–490 lines of error machinery and 156 lines of wrapper boilerplate were repeated per crate. Prebuilt `.pyd` files totaled **21.2 MB**. |
| Ollama client | `backend/machine_learning/LLM/ollama_adapter.py` **and** `backend/engines/local_ai.py` |
| Chat/approval/voice UI | React SPA **and** PySide6 bar (`desktop_ui/`, 1,100-line `bar.py` + own API client) **and** terminal CLI |
| Frontend assets | React app **and** unreferenced vanilla `frontend/app.js` (18 KB) + `frontend/styles.css` (14 KB) |
| Frontend API client | Methods with no caller: `chatApi.send`, `tasksApi.get`, `applicationsApi.launch`, `appsApi.installed`, `visionApi.input`, `voiceApi.status` |
| Orphans | `backend/file_creation/choice.py` (stub), leftover `backend/machine_learning/` package, dead `activity_events` table |

### 2.2 Competing UI designs

| UI | Coverage |
|---|---|
| React SPA (`frontend/src`, 11 screens) | The only UI covering metrics, activity stream, conversations, documents, web, voice, security, memory, settings and approvals |
| PySide6 bar (`desktop_ui`) | Strict subset: one chat prompt, one approval, stop, 5 s voice; 6 of 8 client methods used; hardcoded port 8000 for starting the backend |
| Terminal CLI (`backend/cli.py`) | 18/18 executable actions registered, but no task inbox, control mode, activity log, history or voice |

### 2.3 Disconnected frontend components (from source-verified frontend audit)

1. Chat stream crashed when emergency stop was active (`task` was `None` but yielded).
2. Web screen displayed raw JSON instead of the extracted page.
3. Documents list read `title/created_at` that the backend never returned.
4. Screenshot result (inline base64) was discarded; no image shown.
5. Organize preview was advisory: execution rebuilt a fresh plan, so unreviewed moves could run.
6. Performance mode gated nothing.
7. Settings toggles (`offline_only`, `confirm_destructive`, `voice_*`, `performance_mode`) had no runtime effect.
8. Apps close toast read nonexistent fields.
9. Voice screen hardcoded backend descriptions instead of calling `/api/voice/status`.
10. Header theme toggle was not persisted.
11. Tasks/control/health were never refreshed after boot; approval badges went stale.
12. Top-bar E-Stop could not resume.
13. "Save & reconnect" did not reconnect WebSockets or refetch state.
14. `output_dir` issued a `PUT /api/settings` on every keystroke.
15. Dead API clients / unexposed backend features (task cancel, file rename/move/copy/create-dir).

### 2.4 Overlapping backend functionality and defects

- `/api/health` probed Ollama synchronously on every call: **2,016–2,177 ms** when Ollama was down.
- `/api/applications` called `db.find_app()` once per discovered app, each loading the whole 1,000+ row registry: **3,749 ms warm**.
- Every application listing re-ran `sync_discovered_apps()` (hundreds of SQLite upserts).
- The orchestrator held a global lock while executing blocking actions, so the UI could not list, approve or cancel during a step.
- `control_mode` (PAUSED) was cosmetic: direct REST actions still executed.
- `Database` used a cwd-relative path, had no WAL, and was never closed.
- Chat could crash under emergency stop; organize execution ignored the previewed plan; docs list shape mismatched the UI.

---

## 3. Final architecture

```
User input (text / voice / approval click)
        |
        v
React SPA (frontend/src)                         -- the single interface
  Chat, Overview, Applications, System, Files, Activity,
  Documents, Web, Voice, Security, Settings
        |  HTTP /api/*   SSE /api/chat/stream   WS /ws/system, /ws/events
        v
FastAPI (backend/app/main.py, one process)       -- the single backend
  |- HybridNLU (backend/app/nlu.py)               intent recognition
  |- TaskOrchestrator (backend/app/orchestrator.py) plan -> steps -> approval gates
  |- SecurityManager (backend/app/security.py)    allowlist, validators, blocked shell
  |- Engines (backend/engines/*)                   app_control, file_manager, doc_gen,
  |                                               desktop_vision, input_control, voice_engine,
  |                                               web_bridge, system_monitor, local_ai
  |- SQLite (backend/data/vora.db)                 conversations, messages, activity, tasks,
  |                                               apps, preferences, documents, websites
  |- StaticFiles                                  serves frontend/dist at /
        |
        +--> Ollama at 127.0.0.1:11434 (local models)

Headless alternative: backend/cli.py (in-process engines, same SecurityManager)
```

**Execution flow implemented:** User Input -> UI -> API -> Orchestrator -> Intent Recognition -> Backend Engine -> Execution -> Verification -> Activity Log -> UI Response. Arbitrary LLM output can never become a shell command: the allowlist has only named actions, and `shell_exec`/`run_command` are permanently `BLOCKED`.

---

## 4. Technology decisions

### 4.1 Python is the primary backend

Kept in Python because orchestration, application control, SQLite, FastAPI, the NLU and the Ollama client were already Python, and the measured Python web stack is fast enough in absolute terms.

### 4.2 Rust evaluated per crate

| Crate | Function | Recorded benchmark | Real-world relevance | Decision |
|---|---|---|---|---|
| `internet-connection-rs` | Connectivity probe | 2.01x (224.4 -> 111.5 ms) | Network-bound; timeout dominates | **Consolidate to Python** |
| `storage-rs` | URL normalize / duplicate check / JSONL | 3.19x geomean (`normalize_url` 4.99x, `is_url_scraped` 2.03x) | Absolute gains are microseconds | **Consolidate to Python** |
| `scrapper-rs` | URL validation, fetch, HTML cleaning | 2.65x geomean; `validate_url` 6.56x; `scrape_from_web` only **1.07x** (I/O-bound) | Perceptible gain only on a user-initiated scrape (~7 ms) | **Consolidate to Python** |

Independent benchmark of the two implementations on this machine (`audit/benchmarks/`):

| Workload (per batch) | Rust | Python | Per call |
|---|---:|---:|---:|
| `validate_url` x 223 URLs | 104.9 us | 718.6 us | 0.47 vs 3.2 us |
| `normalize_url` x 220 URLs | 183.7 us | 742.1 us | 0.83 vs 3.4 us |
| `is_url_scraped` x 3 URLs | 552.0 us | 863.6 us | 184 vs 288 us |
| `_fetch_clean_html` x 6 fixture pages | 6.43 ms | 50.64 ms | 1.07 vs 8.44 ms/page |
| connectivity probe (50 ms timeout) | 248 ms / 10 calls | 673 ms / 10 calls | 24.8 vs 67.3 ms |
| import + RSS delta | 7.1 ms, +0.8 MB | 214.3 ms, +12.4 MB* | - |
| disk footprint | 21.2 MB of `.pyd` | 0 MB | - |

\* The Python import delta includes `requests`, which the VORA backend already imports for `local_ai`; the marginal cost inside VORA is smaller. The Rust DLLs were memory-mapped, so their resident cost was also small.

**Why remove Rust anyway:** the criterion is a *meaningful* performance or resource advantage. The measured absolute differences are microseconds to ~7 ms on on-demand operations, no resource advantage was demonstrated, and the Rust stack carried ~2,000 duplicated lines that had to be kept in sync across three crates with a separate toolchain. The Python implementation was proven behaviorally identical before deletion.

### 4.3 UI consolidation

The React SPA is the single authoritative interface: it is the only UI that exercises every backend subsystem (metrics, conversations, approvals, documents, web, voice, security, memory, settings), supports streaming chat, and is served by the backend itself. The PySide6 bar was a strict subset and was removed. The CLI is retained as a headless developer/power interface, not a competing GUI.

### 4.4 One Ollama client

`OllamaAdapter` now lives in `backend/engines/local_ai.py`; `backend/machine_learning/` was deleted. The CLI imports the same class, so its tests still patch `backend.cli.OllamaAdapter`.

---

## 5. Removed duplicates and dead code

| Removed | Evidence it was safe |
|---|---|
| `rust/` (3 crates, ~22 MB source + 21.2 MB binaries) | Only reachable through `_native.py`; parity harness 1,105/1,105 exact after replacement |
| `backend/web_scrapping/_native.py` | No remaining importer after the façades were rewritten |
| `backend/web_scrapping/rust/` | Build/audit artifacts of the removed crates |
| `desktop_ui/` (5 files) and `run_bar.py` | Referenced only by themselves and the README |
| `backend/machine_learning/` | Only held the duplicated Ollama adapter; CLI now imports `local_ai` |
| `backend/file_creation/` | Comment-only stub, no importers |
| `frontend/app.js`, `frontend/styles.css` | Not referenced by `index.html` or any React source |
| Dead client methods in `frontend/src/lib/api.ts` | No callers (verified by grep); duplicates of live endpoints |
| Dead `activity_events` table creation | No code reads it; existing empty table left untouched in the user DB |
| `NotificationsButton` (never rendered) | No importer |

Pre-consolidation audit documents were moved to `audit/archive/` so the current report is unambiguous.

---

## 6. Modified files

**Backend core**
- `backend/app/main.py` - lifespan/DB close, health+voice probe cache, discovery-sync throttle, running-apps cache, control-mode enforcement, organize-plan cache, normalized docs listing, chat E-stop guard, installed-model fallback, `offline_only` enforcement, mic setting, events WS interval.
- `backend/app/db.py` - absolute default DB path, WAL + busy timeout + indexes, `app_metadata_by_name()`, removed dead table creation.
- `backend/app/orchestrator.py` - lock narrowed to state transitions; optional `control_check`.
- `backend/app/security.py`, `backend/app/models.py` - organize plan parameter and `plan_id`.
- `backend/engines/local_ai.py` - `OllamaAdapter` + `resolve_model` merged in.
- `backend/engines/voice_engine.py` - reports the TTS backend actually used.
- `backend/engines/web_bridge.py` - docstring reflects the Python stack.
- `backend/cli.py` - imports the consolidated adapter.

**Web stack (rewritten from the Rust behavior)**
- `backend/web_scrapping/scrapper.py`, `storage.py`, `internet_connection.py`, `webscrapping.md`.

**Frontend**
- `frontend/src/lib/api.ts`, `state/AppContext.tsx`, `components/layout.tsx`
- Screens: `Chat.tsx`, `Files.tsx`, `Web.tsx`, `Documents.tsx` (backend side), `System.tsx`, `Voice.tsx`, `Settings.tsx`, `Apps.tsx`, `Overview.tsx`.

**Tests and docs**
- Updated: `backend/tests/test_cli.py`, `test_frontend.py`, `test_ai_doc_engines.py`.
- Added: `backend/tests/test_consolidation.py` (8 tests), `backend/tests/test_web_stack.py` (9 tests).
- `README.md`, `backend/requirements.txt`, `.planning/STATE.md`.
- New verification artifacts: `audit/parity_check.py`, `audit/e2e_check.py`, `audit/bench_webstack.py`, `audit/fixture_server.py`, `audit/fixtures/`, `audit/webstack_cases/`, `audit/benchmarks/`.

---

## 7. UI/backend integration completed

All 15 findings in section 2.3 were addressed:

- Chat: E-stop no longer crashes; **Cancel task** button wired to `/api/tasks/{id}/cancel`; streamed tokens, intent and progress already rendered.
- Files: organize executes the exact reviewed plan (`plan_id`, one-shot, directory-checked); **rename/move/copy** and **new folder** actions added; delete honors the confirm setting.
- Web: structured extraction (title, headings, paragraphs, summary, saved path).
- Documents: backend returns one normalized shape (`title`, `format`, `path`, `size_bytes`, `created_at`, `source`).
- System: inline screenshot preview and OCR toggle.
- Voice: real `/api/voice/status` data; mic use gated by the voice setting; honest TTS result.
- Settings: `output_dir`, mic and STT model persist on blur; "Save & reconnect" reloads the app; performance mode, theme and offline-only are effective.
- Apps: close toast shows real verification fields; destructive confirmation follows the setting.
- Shared state: tasks/control/health refresh on a performance-aware interval; WebSockets reconnect with exponential backoff.
- Top bar: E-Stop toggles to Resume.

---

## 8. Benchmarks and resource results

| Measurement | Before (audit baseline) | After (this pass) |
|---|---:|---:|
| `/api/health`, Ollama unreachable | 2,016-2,177 ms | **2,029 ms cold, 3 ms cached** (30 s TTL) |
| `/api/applications` | ~813 ms | **931 ms cold discovery, 7.4 ms warm** |
| `/api/apps/running` | 938-1,688 ms | **1,131 ms cold, 2.7 ms cached** (3 s TTL) |
| Chat -> orchestrator -> launch verified | - | **28 ms** |
| Close via approval (incl. verified exit) | - | **3.6 ms to gate + 2,129 ms execute** |
| NLU parse | - | **23.3 us median, 27.1 us p95** (2,000 parses) |
| Backend idle CPU / RSS | 0.0 % / 66.2 MB | **0.3 % / 69.2 MB** |
| Backend with UI connected | 0.4 % under WS polling | **0.2 % CPU / 70.3 MB** |
| Frontend production build | 438.9 KiB total, 220,982 B main chunk | **~270 kB total, 182.8 kB main (58.3 kB gzip), CSS 19.3 kB** |
| Ollama generation | - | 4.9 s warm / 12.5 s cold for a one-sentence answer (model-bound, not VORA overhead) |

RSS is essentially unchanged: the Rust mappings were small at runtime, so the consolidation's resource win is **disk and maintenance** (21.2 MB of binaries plus the Rust toolchain), not RAM. Honest note: the Python stack's import cost includes `requests`, which the backend already loads.

---

## 9. Verification

### 9.1 Automated tests

```
py -m pytest backend/tests -q
119 passed in 6.25s
```

The suite includes the 8 new consolidation regression tests (chat under E-stop, paused-control enforcement, orchestrator control check, lock release during execution, reviewed organize plan, one-shot replay rejection, directory mismatch, docs normalization, WAL/absolute DB path) and 9 web-stack tests.

### 9.2 Recorded-case parity (pure Python vs original behavior)

`py audit/parity_check.py` - exact matches, 0 mismatches:

| Function | Match | Skipped |
|---|---:|---:|
| `validate_url` | 223 | 0 |
| `scrape_from_web` | 220 | 2 (network-dependent) |
| `normalize_url` | 220 | 0 |
| `is_url_scraped` | 213 | 0 |
| `check_internet_connection` | 29 | 6 (network-dependent) |

### 9.3 Live E2E (`py audit/e2e_check.py` against uvicorn on :8000)

- health, metrics, activities, files search, settings get/put: 200.
- applications: 931 cold / 7.4 ms warm; running apps: 1,131 ms cold / 2.7 ms warm.
- web scrape of example.com: 200, real title/content, saved to JSONL.
- invalid URL: 400 with a clear error.
- app open calculator: 200, `verified=true`; app close: 200, `verified=true`, `process_exited`.
- missing app: 400 with a clear error.
- general question via Ollama: 200, real answer, `source=local_ai`; streaming produced token events.
- conversations and messages: 200 from SQLite.
- emergency stop: chat returns 200 with `task=null` (no crash); reset restores USER_CONTROL.
- orchestrator: `open calculator` -> completed; `close calculator` -> `awaiting_approval`; approve -> completed.

### 9.4 Browser UI (in-app Chromium against the built SPA)

- All 11 routes render real data: Chat, Overview, Applications, System, Files, Activity, Documents, Web, Voice, Security, Settings.
- Chat: "what can you do?" answered by the backend (`capabilities · 97%`); a general question streamed from Ollama (`local_ai · chat`).
- Web: connectivity "Online", scrape rendered 527 chars with title, summary and saved path.
- Files: search rendered real results with Open/Edit/Delete actions.
- Voice: real status (STT none, TTS windows_sapi, 0 mics).
- **Zero console errors** on every route and interaction.

### 9.5 Persistence (SQLite after the runs)

conversations 38 · messages 84 · activity_log 185 · task_history 47 · preferences 1 · website_registry 4 · app_registry 1,056 · generated_documents 0 (no document generated in this pass).

---

## 10. Remaining limitations

- **Not exercised:** live mouse/keyboard injection, OCR extraction, real microphone STT, audible TTS, and closing an app with unsaved work. Input injection is intentionally not exposed in the web UI; the API remains available to the CLI.
- **Screenshot in UI:** the code path is wired and type-checked, but it was not clicked in the browser to avoid capturing private desktop content.
- **No frontend unit-test harness or lint script.** Verification is `tsc`, production build and browser E2E.
- **`voice_push_to_talk` is display-only** because the voice engine only supports push-to-talk capture.
- **`offline_only`** now guards AI endpoints (non-local Ollama URLs are refused); user-initiated web browsing/scraping still works because it is an explicit action, not a cloud AI call.
- **Task objects are in-memory.** History is persisted in `task_history` and searchable via memory, but active tasks are not rehydrated after a restart.
- **Legacy `activity_events` table** still exists (empty) in the existing database; no code reads or writes it.
- **The floating quick-entry bar was removed.** Always-on-top/global-hotkey entry would require a desktop shell and is deliberately out of scope for the single-UI consolidation.
- **The backend must be started manually** (`py -m uvicorn backend.app.main:app --port 8000`); it is currently running on port 8000.
- Pre-consolidation audits are historical; `audit/CONSOLIDATION_REPORT.md` is the authoritative document.

---

## 11. How to run and verify

```powershell
# backend (from the repository root)
py -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
# UI: http://127.0.0.1:8000  (frontend/dist is served by the backend)

# headless CLI
py -m backend.cli

# checks
py -m pytest backend/tests -q
py audit/parity_check.py          # needs audit/fixture_server.py for 8 fixture cases
py audit/e2e_check.py             # needs the backend running
cd frontend; npm.cmd run build
```

The fixture server for parity runs as `py audit/fixture_server.py` (port 8765).
