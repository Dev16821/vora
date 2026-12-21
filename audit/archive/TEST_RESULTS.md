# VORA Test Results

**Audit date:** 2026-12-18
**Environment:** Windows 11 (10.0.26300), Python 3.12.10 (system interpreter, no venv), Node v26.15.0, npm 11.21.3, pytest 9.2.0.
**Rule:** only executed commands are reported; everything else is NOT VERIFIED.

## 1. Commands executed and results

| # | Command | Exit | Result |
|---|---|---:|---|
| T1 | `python -m pytest backend/tests -q` (repo root) | 0 | **59 passed in 8.79 s** |
| T2 | `python -m pytest backend/tests -vv` | 0 | same 59 tests, `59 passed in 9.00 s` |
| T3 | `cd frontend; cmd /c "npm run build"` (`tsc -b && vite build`) | 0 | 1608 modules transformed, built in 3.85 s; dist 41 files, 449,391 B total |
| T4 | `cd frontend; npx --no-install tsc -b --pretty false` | 0 | no type errors |
| T5 | `cd frontend; cmd /c "npm run lint"` | 1 | `npm error Missing script: "lint"` — not a rule violation; no lint exists |
| T6 | Backend smoke via `Start-Process` uvicorn on port 18765 (QA attempt) | inconclusive | no listener; process stopped by QA. Superseded by T7 |
| T7 | Real uvicorn server on ephemeral port started by this audit (`backend.app.main:app`, real handlers), 10 endpoints + 10 s WS probe, then terminated | 0 | see §2 |
| T8 | In-process `TestClient` with temp DB and real handlers (12 requests) | 0 | see §2 |
| T9 | Windows app probes (discovery, resolution, Calculator launch/UWP launch, error paths) | 0 | see §3 |
| T10 | Read-only SQLite queries on `backend/data/vora.db` | 0 | see §4 |
| T11 | Bounded Python performance probes (metrics latency, health latency, WS load, RSS/CPU) | 0 | see §5 |

**Not run:** no frontend unit/E2E tests exist; no live mouse/keyboard injection; no `close_application`; no real Ollama inference (Ollama not running); no real STT/TTS; no OCR; no Tauri build (no Tauri project exists).

## 2. Runtime endpoint results

Real server (T7): `health` 200/2.0–2.2 s · `system/metrics` 200/7.7–18.7 ms · `active-window` 200/13.1 ms · `activities` 200/2.1 ms · `voice/status` 200/11.4 ms · `control/status` 200/17.1 ms · `apps/running` 200/938 ms · `apps/installed` 200/813 ms · `chat` (execute=false) 200/64.4 ms.
In-process (T8): `health` 200/2136 ms · `metrics` 200/18.7 ms · `active-window` 200/4.6 ms · `apps/installed` 200/772.8 ms · `applications` 200/21.4 ms · `apps/running` 200/1687.8 ms (first-call psutil warmup) · `activities` 200/9.6 ms · `voice/status` 200/13.4 ms · `control/status` 200/4.3 ms · `files/search` 200/9.8 ms · **`files/rename` with `confirm: true` → 403** `Action 'rename_file' received disallowed parameters: ['_confirmed']`.
App factory in-process: `APP_FACTORY_OK`, `ROUTE_COUNT 49` (44 HTTP + 1 WS + 4 FastAPI defaults), `HAS_HEALTH`, `HAS_CHAT`, `HAS_WS` all true.

## 3. Windows integration probes (T9)

- Discovery: 139 apps in 0.844–1.115 s (56 shortcut, 51 win32, 32 UWP). Real.
- `resolve_application`: `notepad` → `C:\WINDOWS\system32\notepad.exe`; `calculator` → `calc.exe`; unknown → `FileNotFoundError`; `notepad & calc` and raw paths → `ValueError`.
- `list_running_apps`: 166 processes in 1.238 s (real psutil).
- `list_windows`: 14 titled windows; `active_window` matched raw Win32 exactly.
- Launch probes: win32 Calculator `verified: True` in 0.055 s (but stale stub PID reported); UWP Calculator `verified: True, new_window` in 0.516 s. Probes terminated only the two `CalculatorApp.exe` PIDs they spawned (4548, 22232); user's Notepad (26696), explorer and ApplicationFrameHost untouched.
- `_verify_launch` with a probe-spawned `cmd /c exit 1`: reported `verified: True, new_process` (guard bypassed).
- Notepad launch/close: **NOT VERIFIED** by choice (user had an unsaved Notepad document; `close_application` uses `taskkill /IM Notepad.exe`).

## 4. Database state (read-only)

`activity_events` 0 · `activity_log` 45 · `app_registry` 137 · `conversations` 20 · `generated_documents` 0 · `messages` 40 · `preferences` 0 · `task_history` 16 · `website_registry` 0.

## 4a. Browser smoke test (T12) — in-app Chromium, Vite dev server + backend on a TEMP database

The backend ran on `%TEMP%\opencode\vora_audit\browser-smoke.db` (never the user's `vora.db`). Both servers were started by this audit and stopped afterwards (ports 8000/3000 confirmed free).

| Check | Result |
|---|---|
| App load (`#/welcome` → `#/overview` → `#/files` → `#/chat` → `#/activity`) | loads, title "VORA — Voice Operated Responsive Assistant", **zero console errors** on every visited route |
| Backend status indicator | "Backend: Live" after `/api/health` succeeds through the Vite proxy |
| Live telemetry on Overview | CPU changed 17 % → 12 % over 4 s (WebSocket), memory 11.1/15.3 GB, storage 24 % (363 GB free), battery 100 % charging, active app "Task Manager / Taskmgr" |
| Chat end-to-end | 2 messages sent; both answered by backend (`VORA offline assistant ready…`, `fallback · chat`) |
| **Conversation fragmentation (H3) reproduced** | the 2 chat messages created **2 separate conversations** in SQLite (`conv-191975ba87a6`, `conv-850de07ff78f`, 4 messages) |
| **Files contract bug (H2) reproduced** | from the page: `POST /api/files/search` → `200 {"results":[2 items incl. README.md]}`, but the Files UI shows no README (reads `res.files`) |
| **Emergency stop chain** | `POST /api/emergency-stop` → `{emergency_stop:true}`; control status `mode:"PAUSED"`; `?reset=true` → `{emergency_stop:false}`; `mode:"USER_CONTROL"` |
| Activity screen | renders the 6 real `activity_log` events with timestamps and outcomes |

## 5. Resource measurements (T11)

| Measurement | Value |
|---|---|
| `backend.app.main` import | 0.68 s |
| TCP listener ready after spawn | 1.04 s |
| `get_system_metrics()` average (20 calls) | 5.75 ms |
| `/api/health` latency (5 samples) | 2016–2177 ms (Ollama connect timeout 2.0 s) |
| `local_ai.is_available()` when Ollama absent | 2018 ms |
| Backend idle CPU / RSS | 0.0 % / 66.2 MB |
| Backend under WS polling (1.5 s, 10 s) | CPU 0.4 %, RSS 66.3 MB, 8 ticks, ~475 B/tick |
| `POST /api/chat` (no execute) | 64.4 ms |
| Frontend production bundle | 438.9 KiB total; largest chunk 220,982 B |

## 6. What the test suite actually covers

59 backend tests pass, but they lean on mocks: `test_ai_doc_engines.py` mocks `requests`, `webbrowser`, `win32com` and storage; `test_os_engines.py` patches `os.startfile`, `subprocess`, `shutil.which` and Win32 `user32`; `test_phase1_apps.py` mocks discovery/launch/window APIs (one real discovery test); `test_core.py` uses `TestClient` with mock handlers and a mocked AI fallback that supplies the *wrong* schema (`action_id`), masking the real `action` mismatch. No frontend tests exist.

## 7. Verdict

- Builds and the existing test suite are green: **VERIFIED**.
- Green builds do not prove functionality: live probes found 403 on file rename, dropped AI plans, dead activity table, stale launch telemetry and a bypassed exit guard despite the passing suite.
- Browser UI behavior is now **PARTIALLY VERIFIED** (T12): chat, dashboard telemetry, activity feed, emergency stop and navigation work with zero console errors; file listing is broken.
- Untested areas (live input injection, close, voice, OCR, Ollama): **NOT VERIFIED**.
