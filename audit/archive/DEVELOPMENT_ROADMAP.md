# VORA Development Roadmap

**Audit date:** 2026-12-18 · Fault-driven roadmap derived from `BUGS_AND_BOTTLENECKS.md`. **No fixes were implemented as part of this audit.**
Legend: each task lists its blockers/dependencies; IDs match the bug report (C = Critical, H = High, M = Medium, L = Low).

## Five highest-priority next tasks

1. **Fix the confirmation contract and enforce approval on direct REST routes** (C1, C3)
   - `backend/app/main.py:620-637`: strip `_confirmed` before `validate_action`, or declare it as an optional param on `rename_file`/`move_file`/`delete_file` specs.
   - Add `require_confirm=True` (and `confirm` fields in request models) to `/api/apps/close`, `/api/files/organize`, `/api/vision/input`; gate `files_organize(execute=False)` through validation too.
   - Acceptance evidence: `POST /api/files/rename` with `confirm:true` → 200; close/organize/input without confirm → 403; via `/api/chat` behavior unchanged.
2. **Restore local-AI planning** (C2)
   - `backend/app/nlu.py:88`: read `raw_step.get("action")` (keep `action_id` fallback); update `backend/tests/test_core.py:137-149` to the real schema; add an integration test using `local_ai.generate_action_plan`'s actual output shape.
3. **Deduplicate activity logging** (H1)
   - Remove or rename the shadowed pair in `backend/app/db.py` (`:336`/`:359` vs `:528`/`:566`); decide the public schema (`activity_events` columns vs `activity_log`); align `/api/activities` and `frontend/src/screens/Activity.tsx:54-72`; migrate existing 45 rows if the table changes.
4. **Repair frontend ↔ backend contracts** (H2, H3, H5, F-series)
   - `Files.tsx:101` → `res.results`; `filesApi.remove` → query params; `Chat.tsx` retain `res.conversation_id`; add `/api/conversations` + `/api/conversations/{id}/messages`; `Automations.tsx` render live tasks when `workflows` is empty.
5. **Make safety controls real** (C4, H8/H9 partial)
   - Enforce `control_mode` in `_run_guarded` and orchestrator step execution; implement physical-input yield detection (`GetLastInputInfo` baseline + cursor drift) before input injection; gate WS/polling on `perfMode`; register an OS-global emergency hotkey once a desktop shell exists.

## Dependency-aware roadmap

### Milestone 0 — Backend contract fixes (no dependencies)
- C1 `_confirmed` ordering; C3 `require_confirm` on bypass routes.
- C2 NLU action key.
- H1 activity dedupe.
- H10 declare `requests`, `send2trash` in `requirements.txt`; M5 UWP heuristic; M6 protect explorer.
- Exit criteria: reproduced-bug probes flip to expected results; `python -m pytest backend/tests` stays green; new regression tests added for each.

### Milestone 1 — Frontend integration (depends on M0 for file operations)
- H2 files search/delete wiring; H3 conversation id retention + history endpoints (backend part can start in M0); H5 automations live tasks; M3 network unit; M7 remove/isolate legacy `/v1` client; M8 remove fake-success toasts or wire them; L1 title.
- Exit criteria: file list renders real results; rename/delete work end-to-end; conversation survives a page reload.

### Milestone 2 — Safety & control (depends on M0; hotkey depends on M4)
- C4 enforce `control_mode`; physical-input detection; OS-global emergency stop (needs the Tauri shell from M4); H4 launch-verification fixes (one-title-per-PID map, immediate-exit guard, `ok` reflects `verified`).
- Exit criteria: input injection aborts on user mouse/keyboard activity; PAUSED actually halts execution; verified launch reports real PID/title or `verified:false`.

### Milestone 3 — Efficiency (depends on M1 for UI state)
- H6 cache the Ollama availability probe (e.g. 30 s TTL) or move it out of `/api/health`; H7 cache/throttle `apps/running`/`apps/installed`; H8 perfMode gates WS + polling; M9 WS reconnect/backoff; M10 guard shared metric globals; M2 narrow orchestrator lock scope.
- Exit criteria: `/api/health` < 150 ms with Ollama down; efficiency profile produces zero polling traffic; measured before/after in `TEST_RESULTS.md` style.

### Milestone 4 — Desktop packaging (depends on M0–M2 for a stable app; can start in parallel with M3)
- Tauri 2 wrapper (`src-tauri/`, `tauri.conf.json`, `Cargo.toml`), backend sidecar supervision, tray, autostart, single-instance, global hotkey, offline fonts (H9).
- Exit criteria: one installable Windows build starts frontend + backend, tray/autostart toggles actually call Tauri APIs.

### Milestone 5 — Quality gates (continuous; final verification after M4)
- Frontend test harness (Vitest + Testing Library) and lint; unmocked FastAPI integration tests; task persistence hydration (M1); settings enforcement (H9); `Database.close()`/WAL (M11).
- Exit criteria: CI-style `pytest && tsc && vite build && vitest && lint` all green, with at least one real-server E2E test per critical flow.

## Suggested milestone sequence and rationale
`M0 → M1 → M2 → M3 → M4 → M5`, with M4 framework work allowed in parallel after M0 because packaging does not depend on UI wiring, while the global hotkey part of M2 depends on M4. The audit found no evidence that a rewrite is needed: each item above is a localized contract or wiring fix.

## Do not do (from audit evidence)
- Do not trust the existing green test suite as proof of functionality (it masks C2 and never exercises C1/C3).
- Do not build further UI features on `mock.ts` empty seams without wiring.
- Do not claim Tauri/desktop integration until `src-tauri/` exists.
