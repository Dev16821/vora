# VORA Functional Audit

**Audit date:** 2026-12-18
**Scope:** every functional area listed in the audit objective, assessed against source and (where safe) live Windows runtime probes.
**Statuses used:** VERIFIED · PARTIALLY WORKING · IMPLEMENTED BUT UNTESTED · MOCKED · NOT IMPLEMENTED · BROKEN · NOT VERIFIED

**Evidence sources:** in-process `TestClient` against a temp DB with real engine handlers; a real uvicorn server started by this audit on an ephemeral port (terminated afterwards); bounded Windows probes (Calculator only; user's unsaved Notepad was never touched); read-only SQLite queries; source inspection.

---

## 1. Functional status matrix

| Area | Status | Evidence |
|---|---|---|
| Application discovery | VERIFIED | `discover_installed_applications` (`app_control.py:288-353`) merged Win32/Registry/Start Menu/UWP: 139 apps in 0.84–1.12 s live; `/api/apps/installed` 200 in 812 ms (27 KB) on real server; DB `app_registry` 137 rows |
| Application launching (Win32) | VERIFIED | `open_application` (`app_control.py:556-611`) launched Calculator via `os.startfile` in 0.055 s (`verified: True`); probe terminated only the CalculatorApp.exe PIDs it spawned |
| Application launching (UWP) | VERIFIED (single run) / PARTIALLY WORKING | `explorer shell:AppsFolder` path verified 0.516 s for Calculator; timing-dependent across apps |
| Launch verification | PARTIALLY WORKING | `_verify_launch` (`app_control.py:469-553`): for Win11 stub apps reports the transient stub PID (`calc.exe` 26912, empty title) while the real app runs as `CalculatorApp.exe`; one-title-per-PID map (`:113`) proven wrong with explorer.exe (4 titled windows) |
| Immediate-exit guard | BROKEN | `_verify_launch:490-493,516-524`: a real `cmd /c exit 1` was reported `verified: True, new_process` |
| Missing application handling | VERIFIED | `resolve_application` raises `FileNotFoundError` (`app_control.py:447`); `_handle_open_app` logs `APPLICATION_NOT_FOUND` (`main.py:104-112`); DB shows 2 such events; shell-metachar and raw-path inputs rejected (`:159-167`) |
| Application aliases | VERIFIED | static `KNOWN_APP_ALIASES` (`app_control.py:35-69`) + SQLite `aliases_json` merged in `main.py:81-104`; all 137 DB rows carry aliases |
| Protected-process close guard | VERIFIED (read-only) | `_resolve_running_process_name` rejects `svchost` (`app_control.py:614-649`); actual `close_application` NOT VERIFIED (unsafe with user's unsaved Notepad open); `explorer.exe` not protected |
| SQLite persistence | PARTIALLY WORKING | 9 tables live (see architecture §4); CRUD via `Database`; no WAL, no close(), settings inert |
| Activity logging | BROKEN (contract) / works in practice | Duplicate methods: `activity_log` (45 rows) wins over `activity_events` (0 rows); `/api/activities` returns entries lacking top-level `application`/`task_id`/`error` (`db.py:528-589`) that `Activity.tsx:54-72` still reads |
| CPU/RAM/disk/network monitoring | VERIFIED | `system_monitor.get_system_metrics` 5.75 ms avg, real psutil values matching Windows; REST 7.7–18.7 ms; WS payload ~475 B |
| Active application detection | VERIFIED | `desktop_vision.active_window` (`:189-203`) exactly matched raw `GetForegroundWindow`/`GetWindowThreadProcessId` (hwnd 1050920, pid 17708, "OpenCode", 1294×807) |
| Frontend/backend integration | PARTIALLY WORKING | browser-verified (T12): chat, dashboard, activity, e-stop work with zero console errors; `Files`, `Automations` broken by contract mismatches (below) |
| WebSocket updates | VERIFIED | `/ws/system` (`main.py:765-781`): 8 ticks in 10 s at interval 1.5, server CPU 0.4 %, RSS stable 66.2→66.3 MB; in-browser CPU value changed 17 %→12 % over 4 s; no reconnect and no performance-mode gate (`AppContext.tsx:352-383`) |
| Mouse/keyboard automation | IMPLEMENTED BUT UNTESTED (live) | `input_control.py` uses Win32 `SendInput`/`mouse_event` with bounds + emergency-stop checks (`:150-327`); unit tests mock user32; no live injection was performed (would move the user's cursor) |
| Physical input detection | NOT IMPLEMENTED | no `GetLastInputInfo`/`SetWindowsHookEx`/low-level hooks anywhere in `backend/` |
| User-priority control | NOT IMPLEMENTED (enforcement) | `control_mode` is written (`main.py:365,566,571,791,798,808`) and read only by `_get_control_status` (`:368-379`); no gate in `_run_guarded`, orchestrator, NLU or engines; PAUSED does not halt running steps |
| Voice recognition (STT) | IMPLEMENTED BUT UNTESTED / unavailable | `/api/voice/status` → `stt_available: false`, `mics: []`; vosk/whisper absent (`voice_engine.py:107-125`) |
| Voice synthesis (TTS) | IMPLEMENTED BUT UNTESTED | Windows SAPI detected (`tts: windows_sapi`); actual speech output not exercised |
| Local AI integration | BROKEN (NLU planning) | Ollama not running (probe: connect timeout, `available: False`); plan schema mismatch drops all AI steps (`nlu.py:88` vs `local_ai.py:202`) — reproduced live with a stub returning the real schema |
| Offline operation | PARTIALLY WORKING | local features work without internet; `offline_only=True` default is never enforced for `/api/web/*` or doc-gen research; Google Fonts CDN in `index.html:9-11` |
| Tauri/Windows integration | NOT IMPLEMENTED | no wrapper; `Ctrl+Shift+X` emergency stop is browser-window-scoped (`App.tsx:75-82`); Settings "launch at sign-in"/"tray" toggles are local state only (`Settings.tsx:98-99,142-143`) |

## 2. Frontend → backend contract gaps (verified from source)

| # | Gap | Evidence |
|---|---|---|
| F1 | File search results never render | backend returns `{"results": [...]}` (`main.py:643`); `filesApi.search` is typed `{files}` (`api.ts:330-335`); `Files.tsx:101` reads `res.files` — **reproduced in the browser**: API returned 2 results incl. README.md, UI showed none |
| F2 | File delete always fails | `filesApi.remove` sends a JSON body on `DELETE` (`api.ts:366-371`); backend expects query params (`main.py:665-667`) → 422 |
| F3 | Rename/move always fail | backend rejects `_confirmed` (`main.py:623-629`, `security.py:309-312`) — reproduced: `POST /api/files/rename` with `confirm: true` → 403 |
| F4 | Chat conversation continuity lost | `Chat.tsx:167-175` discards `res.conversation_id`; `convId` never updated; conversation list comes from empty `mock.ts:30`, so every message creates a new server conversation (`main.py:436-443`) — **reproduced in the browser**: 2 messages → 2 conversations in the DB |
| F5 | Chat fallback stream targets nonexistent API | `Chat.tsx:218` → legacy `api.chat.stream` → `/v1/chat/completions` (`endpoints.ts:72,93`); backend has no `/v1/*` routes |
| F6 | Automations screen always empty | `workflows = []` (`mock.ts:101`); `Automations.tsx:82,157` short-circuits on `if (!wf)` and hides live `AppContext.tasks` |
| F7 | Network rate unit wrong | backend returns KiB/s (`system_monitor.py:72-73`); Overview divides by 1000 and labels "Mbps" (`Overview.tsx:101-102,389`) → ~8× understated |
| F8 | Performance profile does not control polling | `perfMode` is only a CSS class (`App.tsx:121-125`; `globals.css:134-141` suppresses transitions); WS (1.5 s) and System-screen polling (1 s/5 s, `System.tsx:82-85`) run regardless |
| F9 | Duplicate telemetry | global WS every 1.5 s (`AppContext.tsx:358`) plus `System.tsx` HTTP polling every 1–5 s on the same screen |
| F10 | Fake-success UI actions | 21 success toasts with no backend call, e.g. `Activity.tsx:153` export, `Exports.tsx:383` download, `Security.tsx:197` approve, `Settings.tsx:151` update check |
| F11 | Screens backed only by empty mocks | `Welcome`, `Explain`, `Library`, `Automations` have zero API call sites; `Overview` has none (falls back to zeroed `systemSnapshot`) |

## 3. Backend-only gaps

| # | Gap | Evidence |
|---|---|---|
| B1 | Settings stored but never enforced | `offline_only`, `performance_mode`, `voice_enabled`, `voice_mic` used only in `models.py` + tests |
| B2 | Doc generation ignores local-AI settings | `_handle_create_doc` passes only `output_dir` (`main.py:189-208`); `doc_gen.py:330-340` has no `base_url`; `local_ai.generate_text` defaults to `127.0.0.1:11434` |
| B3 | Task list is in-memory only | `orchestrator._tasks` (`orchestrator.py:26-31`); `task_history` (16 rows) never hydrated; `db.list_tasks` unused |
| B4 | No conversation retrieval endpoint | `db.get_messages`/`list_conversations` (`db.py:169-218`) unused by any route |
| B5 | Undeclared deps | `requests`, `send2trash` |
| B6 | `/api/health` costs ~2 s when Ollama is down | measured 2.0–2.2 s per call (connect timeout 2.0 s in `local_ai.is_available`), repeated on every poll |

## 4. Runtime endpoint results (real uvicorn server on ephemeral port, real handlers)

| Endpoint | Status | Latency |
|---|---|---:|
| `GET /api/health` | 200 (357 B) | 2016–2177 ms |
| `GET /api/system/metrics` | 200 (472–476 B) | 7.7–18.7 ms |
| `GET /api/system/active-window` | 200 (181 B) | 13.1 ms |
| `GET /api/activities?limit=5` | 200 (1284 B) | 2.1 ms |
| `GET /api/voice/status` | 200 (162 B) | 11.4 ms |
| `GET /api/control/status` | 200 (116 B) | 17.1 ms |
| `GET /api/apps/running` | 200 (29,298 B) | 938.3 ms |
| `GET /api/apps/installed` | 200 (27,021 B) | 812.5 ms |
| `POST /api/chat` (execute=false) | 200, intent `open_app`, source `deterministic` | 64.4 ms |
| `POST /api/files/rename` (confirm=true) | **403** "received disallowed parameters: ['_confirmed']" | 4.1 ms |

Server: idle CPU 0.0 %, RSS 66.2 MB; during 10 s WS polling CPU 0.4 %, RSS 66.3 MB. TCP listener ready ~1.04 s after spawn; `backend.app.main` import 0.68 s.

## 5. What could not be inspected

- `close_application` (taskkill) live behavior and HTTP error mapping for close: NOT VERIFIED — would risk killing the user's unsaved Notepad; no user process was terminated.
- Live mouse/keyboard injection: NOT VERIFIED by choice (would manipulate the user's cursor/keyboard).
- Real voice STT/TTS output: NOT VERIFIED (no STT backend, no microphones reported; TTS not exercised).
- Live Ollama inference: NOT VERIFIED (Ollama not running).
- OCR text extraction: NOT VERIFIED (`pytesseract`/Tesseract absent).
- Frontend behavior in a browser: **PARTIALLY VERIFIED** (T12 browser smoke test, in-app Chromium against a temp-DB backend): navigation, live WS telemetry, chat round-trip, activity feed and emergency stop all worked with zero console errors; file listing was confirmed broken. No automated frontend tests exist.
