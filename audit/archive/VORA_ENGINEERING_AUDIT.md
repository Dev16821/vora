# VORA Engineering Audit — Consolidated Report

**Audit date:** 2026-12-18
**Repository:** `C:\Users\Deviprasad\Desktop\projects\VORA`
**Companion reports (this audit):** `audit/ARCHITECTURE_AUDIT.md`, `audit/FUNCTIONAL_AUDIT.md`, `audit/TEST_RESULTS.md`, `audit/BUGS_AND_BOTTLENECKS.md`, `audit/DEVELOPMENT_ROADMAP.md`
**Non-modification compliance:** no file under `backend/`, `frontend/` or `README.md` was edited; no dependencies were installed; the only files written are these audit reports. The only processes terminated were ones this audit started (uvicorn on ephemeral ports, two CalculatorApp.exe instances from the launch probes).

**Audit method:** independent re-verification of source and runtime. Previous reports (`VORA_ENGINEERING_AUDIT.md` at the root and the earlier `audit/*.md`) were treated as leads only, never as evidence. Six audit workstreams were delegated; the Architecture, Backend, Windows-integration and QA agents completed. The Frontend and Performance agents hit a provider usage limit, so those two areas were completed directly by the main agent through source inspection and measured probes.

---

## A. Executive summary

VORA is a **real, partially integrated local-first Windows AI assistant**, not a mock-only prototype and not a finished desktop application.

What exists and works: a FastAPI backend (44 HTTP routes + 1 WebSocket), SQLite persistence (9 tables), a security allowlist with emergency stop, real Windows application discovery (139 apps, ~0.8–1.1 s), real app launching via Win32/UWP, real process/window/active-window detection, real system metrics, and a React 18 SPA that talks to it.

What is broken or missing: destructive file REST endpoints always fail (403), the local-AI planning fallback silently drops every step, CONFIRM-level actions can be executed without approval via direct REST, "user-priority control" is cosmetic and no physical-input detection exists, the activity-log table is dead due to duplicate methods, launch verification reports stale PIDs, and there is **no desktop wrapper** (no Tauri) despite UI claims.

Measured quality gates: backend suite `59 passed` (8.79 s), frontend `tsc -b && vite build` exit 0, but no frontend tests and no lint exist. The backend is light: 0.0 % CPU / 66.2 MB RSS idle, 0.4 % CPU under 1.5 s WebSocket polling.

**Overall verdict:** early-stage alpha core with a sound architecture. Not production-ready. The dominant problems are contract bugs and safety-gate gaps, not missing architecture.

## B. Architecture and module inventory

| Layer | Contents |
|---|---|
| Frontend | React 18 + TypeScript + Tailwind 3 (Vite 6), 14 screen modules for 15 hash routes, 5 shared component files, `state/AppContext.tsx`, `lib/api.ts` (active client) + legacy `lib/api/*` (`/v1/*`, dead), `lib/mock.ts` (all exports empty/zeroed) |
| Backend core | `app/main.py` (FastAPI factory, 44 HTTP + 1 WS routes), `app/db.py` (SQLite), `app/models.py` (Pydantic v2), `app/nlu.py` (`HybridNLU`, 18 intents), `app/orchestrator.py` (`TaskOrchestrator`), `app/security.py` (`SecurityManager`, 18 allowlisted actions + 2 blocked) |
| Engines | `app_control`, `desktop_vision`, `doc_gen`, `file_manager`, `input_control`, `local_ai`, `system_monitor`, `voice_engine`, `web_bridge` (loaded dynamically) |
| Data | `backend/data/vora.db` — app_registry 137, activity_log 45, messages 40, conversations 20, task_history 16, activity_events 0, preferences 0, generated_documents 0, website_registry 0 |
| Desktop shell | **absent** — no `src-tauri/`, `Cargo.toml` or `tauri.conf.json` |
| Tests | 5 pytest modules, 59 tests; 0 frontend tests |

Process topology: two-process dev setup (Vite :3000 → proxy → FastAPI :8000), no supervisor, no service, no packaging. No ASGI lifespan; the DB is opened at import and never closed.

## C. Feature status matrix

Statuses: VERIFIED · PARTIALLY WORKING · IMPLEMENTED BUT UNTESTED · MOCKED · NOT IMPLEMENTED · BROKEN · NOT VERIFIED

| Feature | Status | Key evidence |
|---|---|---|
| Application discovery | VERIFIED | 139 apps live (Win32/Registry/Start Menu/UWP), `app_control.py:288-353` |
| Application launching | VERIFIED | Calculator launched, `verified: True`, 0.055 s (Win32) / 0.516 s (UWP) |
| Launch verification | PARTIALLY WORKING | stale stub PID & empty title for Win11 store apps; one-title-per-PID map (`app_control.py:113`); immediate-exit guard bypassed (live-proven) |
| Missing application handling | VERIFIED | `FileNotFoundError` + `APPLICATION_NOT_FOUND` logging (`app_control.py:447`, `main.py:104-112`) |
| Application aliases | VERIFIED | static + SQLite `aliases_json` merge (`main.py:81-104`) |
| SQLite persistence | PARTIALLY WORKING | real 9-table DB; no WAL/close; settings inert |
| Activity logging | BROKEN (contract) | duplicate `record_activity`/`list_activities` (`db.py:336/359` shadowed by `528/566`); `activity_events` 0 rows |
| CPU/RAM/disk/network monitoring | VERIFIED | real psutil values; `get_system_metrics` 5.75 ms avg |
| Active application detection | VERIFIED | `active_window` matched raw Win32 exactly |
| Frontend/backend integration | PARTIALLY WORKING | files search/delete/rename broken in UI; chat loses conversation id; automations empty |
| WebSocket updates | VERIFIED (transport) | 8 ticks/10 s at 1.5 s, ~475 B, 0.4 % CPU; no reconnect; not gated by perf mode |
| Mouse/keyboard automation | IMPLEMENTED BUT UNTESTED (live) | `input_control.py:150-327`; unit-tested with mocked user32 only |
| Physical input detection | NOT IMPLEMENTED | no hooks / `GetLastInputInfo` anywhere |
| User-priority control | NOT IMPLEMENTED (enforcement) | `control_mode` only read by `_get_control_status` (`main.py:368-379`) |
| Voice recognition | IMPLEMENTED BUT UNTESTED | `stt_available: false`, mics `[]`; TTS SAPI detected but not exercised |
| Local AI integration | BROKEN (NLU) | `"action"` vs `"action_id"` mismatch reproduced live; Ollama not running |
| Offline operation | PARTIALLY WORKING | local features work; `offline_only` unenforced; Google Fonts CDN in `index.html` |
| Tauri/Windows integration | NOT IMPLEMENTED | no wrapper; browser-scoped hotkey; fake tray/autostart toggles |

## D. Actual end-to-end test results

| Check | Result |
|---|---|
| `python -m pytest backend/tests -q` | **59 passed in 8.79 s**, exit 0 |
| `npm run build` (tsc + vite) | exit 0, 1608 modules, 3.85 s, 438.9 KiB dist |
| `npx tsc -b` | exit 0 |
| `npm run lint` | exit 1 — no lint script exists |
| Real uvicorn server on ephemeral port | all 9 GET endpoints 200; `POST /api/chat` 200 (intent `open_app`, 64.4 ms); `POST /api/files/rename` **403** |
| WS `/ws/system` | 8 ticks in 10 s, ~475 B each; in-browser CPU display changed 17 %→12 % over 4 s |
| Browser smoke (in-app Chromium, temp DB) | zero console errors on 5 routes; chat round-trip OK; emergency stop trigger/reset OK; Files list confirmed broken |
| Windows probes | discovery/resolution/launch/error paths verified; user's Notepad left untouched |
| Database queries | read-only, 9 tables inspected |

Details and exact commands: `audit/TEST_RESULTS.md`.

## E. Frontend/backend integration gaps

1. `Files.tsx:101` reads `res.files`; backend returns `{"results": ...}` (`main.py:643`, `api.ts:330-335`).
2. `filesApi.remove` sends a JSON body on DELETE; backend expects query params → 422 (`api.ts:366-371` vs `main.py:665-667`).
3. Rename/move fail 100 % of the time due to the `_confirmed` validation ordering (`main.py:623-629`).
4. Chat discards `res.conversation_id` (`Chat.tsx:167-175`); no conversation retrieval endpoint exists.
5. Chat fallback streams from nonexistent `/v1/chat/completions` (`Chat.tsx:218`, `endpoints.ts:72,93`).
6. Automations hides live tasks behind always-empty `workflows` (`Automations.tsx:82,157`, `mock.ts:101`).
7. Overview mislabels KiB/s as Mbps (`Overview.tsx:101-102,389`).
8. Performance profile does not gate WebSocket/polling despite README claims (`AppContext.tsx:352-383`, `globals.css:134-141`).
9. 21 success toasts without backend effect; tray/autostart toggles are local state (`Settings.tsx:98-99,142-143`).

## F. Critical bugs and technical bottlenecks

Critical: C1 file rename/move/delete always 403 · C2 local-AI plans discarded · C3 CONFIRM actions bypass approval on direct REST · C4 no real user-priority control or physical-input detection, browser-scoped e-stop.
High: activity-log shadowing · files UI never renders results · chat continuity lost · stale launch verification + bypassed exit guard · automations dead UI · `/api/health` ~2.0 s when Ollama is down · `apps/running` 0.94 s / `apps/installed` 0.81 s per call · perf profile ineffective · settings inert · undeclared `requests`/`send2trash`.

Full list with file/line evidence: `audit/BUGS_AND_BOTTLENECKS.md`.

## G. Actual resource measurements

| Metric | Measured |
|---|---|
| Backend idle CPU / RSS | 0.0 % / 66.2 MB |
| Backend under WS polling (1.5 s, 10 s) | 0.4 % CPU, 66.3 MB RSS |
| `get_system_metrics()` | 5.75 ms avg (20 calls) |
| `/api/health` (Ollama down) | 2016–2177 ms per call |
| `apps/running` / `apps/installed` | 938 ms / 813 ms |
| `POST /api/chat` (no execute) | 64.4 ms |
| Frontend production bundle | 438.9 KiB total; main chunk 220,982 B |
| App discovery | 0.84–1.12 s for 139 apps |

## H. Missing implementations

- Tauri/desktop shell, tray, autostart, OS-global hotkey, single-instance, backend sidecar supervision.
- Physical user-input detection and enforced user-priority/`control_mode`.
- Conversation history API and UI rehydration.
- Task persistence hydration (`task_history` written, never read).
- Settings enforcement (`offline_only`, `performance_mode`, `voice_*`).
- Frontend tests, lint, and unmocked integration tests.
- Offline asset strategy (Google Fonts CDN currently required).

## I. Five highest-priority next tasks

1. Fix `_confirmed` ordering and enforce `require_confirm` on `/api/apps/close`, `/api/files/organize`, `/api/vision/input`.
2. Fix the NLU `"action"` vs `"action_id"` contract and the masking test.
3. Deduplicate `record_activity`/`list_activities` and reconcile the activity API schema with the UI.
4. Repair frontend contracts: files search/delete, chat conversation id + history endpoints, automations live tasks.
5. Make safety real: enforce `control_mode`, add physical-input yield detection, gate polling on performance mode, OS-global e-stop once a shell exists.

## J. Dependency-aware roadmap

- **M0 (no deps):** backend contract fixes (C1, C2, C3, activity dedupe, declared deps).
- **M1 (after M0):** frontend integration fixes (files, chat, automations, units, legacy client).
- **M2 (after M0; hotkey after M4):** safety & control enforcement, launch-verification fixes.
- **M3 (after M1):** efficiency (health caching, apps caching, perf-mode gating, WS reconnect).
- **M4 (parallel after M0):** Tauri 2 packaging, tray/autostart, offline fonts.
- **M5 (continuous):** tests, lint, persistence hydration, settings enforcement.

Details and exit criteria: `audit/DEVELOPMENT_ROADMAP.md`.

## K. Recommended next milestone

**Milestone 0** (backend contract fixes) — it unblocks the UI repairs and the safety work, is small and fully understood, and every fix is verifiable with the probes already documented in this audit.

## L. Limitations

NOT VERIFIED in this audit: live mouse/keyboard injection, `close_application` (unsafe with the user's unsaved Notepad), real voice STT/TTS output, OCR extraction, and live Ollama inference. Browser-level frontend behavior was smoke-tested in the in-app Chromium (T12) and is PARTIALLY VERIFIED, not covered by automated tests. No user processes were terminated and no destructive operations were performed.
