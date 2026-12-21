# VORA Bugs and Bottlenecks

**Audit date:** 2026-12-18 · **All items below were verified from source and/or live probes in this audit.** Severity: **Critical** = blocks a core workflow or violates a safety gate · **High** = feature broken or major trust/perf issue · **Medium** = degraded behavior · **Low** = polish.

## Critical

### C1. Destructive file REST endpoints always return 403
- **Files:** `backend/app/main.py:653-668` (`files_rename`, `files_move`, `files_delete`), `main.py:620-637` (`_run_guarded`), `backend/app/security.py:296-317` (`validate_action`).
- **Cause:** `_confirmed` is validated as a parameter *before* being stripped; no `ActionSpec` declares it.
- **Evidence (live):** `POST /api/files/rename` with `confirm: true` → `403 {"detail": "Action 'rename_file' received disallowed parameters: ['_confirmed']"}`.
- **Impact:** rename / move / delete are unusable through the REST API.

### C2. Local-AI action plans are silently discarded
- **Files:** `backend/engines/local_ai.py:150,202` (emits `"action"`), `backend/app/nlu.py:88` (reads `"action_id"`).
- **Evidence (live repro with the real `HybridNLU`):** AI stub with `"action"` → `intent=chat source=fallback steps=0`; with `"action_id"` → `intent=multi_step source=local_ai steps=1`.
- **Impact:** the entire local-AI planning fallback can never execute. `backend/tests/test_core.py:137-149` masks it by mocking `action_id`.

### C3. CONFIRM-level actions execute without approval via direct REST
- **Files:** `main.py:739-743` (`/api/apps/close`), `:669-674` (`/api/files/organize`), `:825-835` (`/api/vision/input`) call `_run_guarded` without `require_confirm=True` while specs are CONFIRM (`security.py:126,182,227-238`). `files_organize(execute=False)` bypasses even `validate_action` (`main.py:674`).
- **Evidence:** backend audit showed 200 with stub handlers for all three; same intents via `/api/chat` correctly pause at `AWAITING_APPROVAL`.
- **Impact:** any local HTTP client can close apps, reorganize files, and inject keystrokes/mouse input with no gate.

### C4. `control_mode` and user-priority control are cosmetic; no physical-input detection
- **Files:** `main.py:365-379,566,571,791,798,808` (writes), `_get_control_status` (only reader). No `GetLastInputInfo`/`SetWindowsHookEx` anywhere in `backend/`.
- **Impact:** "PAUSED"/"ASSISTANT_CONTROL" do not change execution; VORA cannot yield when the user touches the mouse/keyboard.
- Related: `Ctrl+Shift+X` emergency stop is bound to the browser `window` (`frontend/src/App.tsx:75-82`) — not OS-global.

## High

### H1. Duplicate activity methods leave `activity_events` dead
- `backend/app/db.py:336` & `:359` shadowed by `:528` & `:566`. `activity_events` = 0 rows; `activity_log` = 45. Callers passing `task_id`/`error` land in `metadata_json`, and `/api/activities` entries lack top-level `application`/`task_id`/`timestamp` that `frontend/src/screens/Activity.tsx:54-72` expects.

### H2. File search results never render in the UI
- Backend returns `{"results": [...]}` (`main.py:643`); `filesApi.search` typed `{files}` (`frontend/src/lib/api.ts:330-335`); `Files.tsx:101` reads `res.files` → always empty. Delete additionally sends a JSON body on `DELETE` (`api.ts:366-371`) while backend expects query params (`main.py:665-667`) → 422.

### H3. Chat conversation continuity lost
- `Chat.tsx:167-175` discards `res.conversation_id`; conversation list is the empty `mock.ts:30`; each message creates a new SQLite conversation (`main.py:436-443`). No `/api/conversations*` endpoints exist, so history can never be re-loaded. Fallback stream targets dead `/v1/chat/completions` (`Chat.tsx:218`, `lib/api/endpoints.ts:72,93`).

### H4. Launch verification reports stale processes
- `_verify_launch` (`app_control.py:469-553`): Calculator reported stub `calc.exe` PID 26912 with empty title while the real app was `CalculatorApp.exe` 4548; `_get_window_titles_by_pid:113` keeps one title per PID (explorer.exe has 4).
- **Immediate-exit guard broken** (`:490-493,516-524`): probe `cmd /c exit 1` reported `verified: True, new_process`. `open_application` also hardcodes `"ok": True` (`:603`).

### H5. Automations screen hides all live tasks
- `mock.ts:101` `workflows = []`; `Automations.tsx:82,157` `if (!wf)` → empty state always; live `AppContext.tasks` never shown.

### H6. `/api/health` costs ~2 s whenever Ollama is down
- Measured 2016–2177 ms per call (`main.py:385-429` → `local_ai.is_available`, 2.0 s connect timeout). The frontend calls it on every mount/manual check with a 5 s timeout, so it works but is slow.

### H7. `apps/running` and `apps/installed` are slow full-scans
- 938 ms / 813 ms per call on the real server (29 KB / 27 KB payload); `apps/installed` re-runs discovery (60 s cache) and is fetched by several screens; `apps/running` enumerates all processes + windows each call.

### H8. Frontend performance profile does not gate polling
- `perfMode` only adds a CSS class (`App.tsx:121-125`, `globals.css:134-141`), contradicting the README claim that efficiency disables polling. Global WS runs at 1.5 s unconditionally (`AppContext.tsx:352-383`), plus `System.tsx:82-85` HTTP polling (1 s/5 s) on the same screen. No WS reconnect logic (`onclose` unhandled).

### H9. Settings are stored but inert
- `offline_only`, `performance_mode`, `voice_enabled`, `voice_mic` are read nowhere outside `models.py`/tests. `offline_only` does not block `/api/web/*` (`main.py:878-891`) or doc-gen research; `index.html:9-11` loads Google Fonts from a CDN, breaking offline styling.

### H10. Undeclared dependencies
- `requests` (imported by `local_ai.py:17`, `web_bridge.py:14`, `web_scrapping/*`) and `send2trash` (`file_manager.delete_file`) are missing from `backend/requirements.txt`; a clean install would silently lose local AI and web engines and permanently delete instead of recycle.

## Medium

- **M1** Task list is in-memory only (`orchestrator.py:26-31`); 16 persisted tasks in `task_history` cannot be approved/cancelled after restart.
- **M2** Orchestrator holds its lock across blocking I/O (`orchestrator.py:79,133`), serializing task execution against task/health endpoints.
- **M3** Network rate unit error: KiB/s ÷ 1000 labeled "Mbps" (`Overview.tsx:101-102,389`) → ~8× understated.
- **M4** `doc_gen` ignores `local_ai_enabled/model/url` (`main.py:189-208`, `doc_gen.py:330-340`).
- **M5** UWP classification false positive (`app_control.py:272`) launches window-class strings as UWP apps.
- **M6** `explorer.exe` not in `PROTECTED_SYSTEM_PROCESSES` (`app_control.py:19-33`) while `close_application` uses `taskkill /IM`.
- **M7** Two parallel frontend API clients; legacy `/v1/*` client is dead code re-exported by `lib/api/index.ts:21-32`.
- **M8** 21 fake-success toast actions with no backend effect (e.g. `Activity.tsx:153`, `Exports.tsx:383`, `Security.tsx:197`, `Settings.tsx:151`); `Settings.tsx:98-99` tray/autostart toggles are local state only.
- **M9** No WS reconnect/backoff; a dropped socket permanently freezes live metrics until remount.
- **M10** In-memory `_net_prev`/`cpu_percent` globals race under concurrent requests (`system_monitor.py:17-84`).
- **M11** No `Database.close()`/WAL; DB opened at import and never closed.
- **M12** Frontend fetches all telemetry once on health check but never refreshes tasks/activities periodically (only WS metrics are live).

## Low

- **L1** `frontend/index.html` title contains a mojibake replacement sequence.
- **L2** Root `package-lock.json` is an empty stub; no root package.json.
- **L3** Empty component directories (`components/ui/`, `components/layout/`) and orphan `backend/file_creation/choice.py`.
- **L4** `noUnusedLocals`/`noUnusedParameters` disabled in `tsconfig.json`.
- **L5** No lint configured (QA: `npm run lint` → missing script).

## Resource bottleneck summary (measured)

| Item | Measured |
|---|---|
| Backend idle | 0.0 % CPU, 66.2 MB RSS |
| WS polling 1.5 s | 0.4 % CPU, +0.1 MB RSS |
| `get_system_metrics` | 5.75 ms |
| `/api/health` with Ollama down | ~2.0 s per call |
| `apps/running` / `apps/installed` | ~0.94 s / ~0.81 s per call |
| Frontend bundle | 438.9 KiB (main chunk 220,982 B) |

The backend is lightweight at idle; the real bottlenecks are the repeated 2 s Ollama timeout on health checks and repeated full process/app enumerations.
