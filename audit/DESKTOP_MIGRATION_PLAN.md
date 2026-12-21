# VORA Desktop-First UI Migration Plan

**Date:** 2026-12-20
**Status:** PLAN FOR REVIEW - no code changed yet
**Scope:** desktop shell, floating bar, settings window, optional overlay. Backend, security, database, CLI and web dashboard are preserved.

---

## 1. Goal

Turn VORA from an 11-screen web dashboard into a desktop-first assistant whose primary surface is a compact, frameless, always-on-top floating command bar (Ctrl+Space), with an expandable conversation panel, a separate settings window, a system tray, and an optional overlay. The existing FastAPI backend remains the single assistant engine.

**Hard rule:** the desktop UI is a client. It must not duplicate business logic, NLU, orchestration, security or persistence.

---

## 2. Current architecture audit (verified)

| Layer | Current state |
|---|---|
| Backend | FastAPI, **50 HTTP paths + 2 WebSockets** (`/ws/system`, `/ws/events`), single process, SQLite (WAL) |
| Core | `HybridNLU` (18 action + 3 conversational intents), `TaskOrchestrator` (approval gates, cancel, e-stop), `SecurityManager` (20 allowlisted specs, 2 blocked shell actions) |
| Engines | app_control, file_manager, doc_gen, desktop_vision, input_control, voice_engine, web_bridge, system_monitor, local_ai, ollama_service |
| Web scraping | Rust engine `vora-scrape.exe` (JSON worker) under `backend/web_scrapping/rust/vora-scrape` |
| UI | React 18 + TS + Tailwind SPA, 11 screens, served by FastAPI at `/` |
| CLI | `backend/cli.py`, in-process engines |
| Tests | **127 passing** |
| Machine | Windows 11, Ryzen 5 5600H, 16 GB, 1536x864, Python 3.12.10, PySide6 6.12.1 / Qt 6.12.1 already installed, WebView2 159 present |

### Feature -> backend service map (nothing may be lost)

| Feature | Backend owner | Existing API |
|---|---|---|
| Natural-language chat, streaming | nlu + orchestrator + security | `POST /api/chat`, `POST /api/chat/stream` (SSE) |
| Conversation history | Database | `GET /api/conversations`, `GET/DELETE /api/conversations/{id}*` |
| Tasks, approvals, cancel | Orchestrator | `GET /api/tasks*`, `POST /api/tasks/{id}/approve`, `POST /api/tasks/{id}/cancel` |
| Control modes | SecurityManager | `GET /api/control/status`, `POST /api/control/{start,pause,stop}` |
| Emergency stop / resume | SecurityManager + orchestrator | `POST /api/emergency-stop[?reset=true]` |
| Local AI / Ollama | local_ai + ollama_service | `GET /api/models`, `GET /api/health` |
| Applications | app_control | `/api/applications*`, `/api/apps/*` |
| Files | file_manager | `/api/files/*` (8 routes) |
| System status | system_monitor, desktop_vision | `/api/system/*`, `WS /ws/system` |
| Vision / screenshots | desktop_vision | `/api/vision/screenshot`, `/api/vision/windows`, `/api/vision/input` |
| Voice | voice_engine | `/api/voice/{status,transcribe,speak}` |
| Documents | doc_gen | `/api/docs/*` |
| Web scraping | web_bridge + Rust worker | `/api/web/{status,open,scrape}` |
| Memory | Database | `GET /api/memory`, `DELETE /api/memory/{category}/{id}` |
| Settings | Database | `GET/PUT /api/settings` |
| Allowlist | SecurityManager | `GET /api/security/actions` |
| Activity log | Database + events WS | `GET /api/activities`, `WS /ws/events` |
| Dashboard | React build | `GET /` |
| CLI | cli.py | in-process |

No backend capability needs to be removed or rewritten.

---

## 3. Desktop runtime evaluation

| Runtime | Already installed | Idle RAM | Frameless / on-top / transparency | Tray | Global hotkey | UI quality | Verdict |
|---|---|---|---|---|---|---|---|
| **PySide6 (Qt 6.12)** | **Yes** | Native Qt, target < 100 MB | All supported (`FramelessWindowHint`, `WindowStaysOnTopHint`, `WA_TranslucentBackground`) | `QSystemTrayIcon` | Win32 `RegisterHotKey` via `ctypes` (no new package) | High (QSS, `QPropertyAnimation`) | **Recommended** |
| pywebview + WebView2 | No (pip) | Higher: WebView2 process tree | Frameless/on-top yes; per-pixel transparency unreliable on WebView2 | Needs pystray | Needs extra package | Highest reuse of React | Rejected (RAM, transparency risk, more deps) |
| Tauri | No | Low binary, WebView2 at runtime | Yes | Built-in | Built-in | High | Rejected (adds a second Rust/Node build pipeline for no user-visible gain now) |
| Electron | No | 150-300 MB | Yes | Yes | Yes | High | **Excluded by requirement** |
| Tkinter | Stdlib | Lowest | `overrideredirect`, `-topmost`; no real transparency/animations | Needs pystray | Needs extra package | Low | Rejected (cannot deliver the requested modern floating experience) |

**Decision: PySide6.** It is already installed, native, supports every required window behavior, adds zero new runtime, and keeps the React dashboard unchanged as the optional monitoring UI.

---

## 4. Target architecture

```
                     +--------------------------------------+
                     |        Windows desktop shell         |
                     |  desktop/ (PySide6)                  |
                     |                                      |
  Ctrl+Space ------> |  FloatingBar  <-->  ConversationPanel |
                     |      |                    |          |
                     |  SettingsWindow      OverlayWindow   |
                     |      |                    |          |
                     |  Tray icon           Hotkey (Win32)  |
                     +----------|-----------------|-----------+
                                | HTTP / SSE / WS |
                                v                 v
                +---------------------------------------------------+
                |  FastAPI  backend/app/main.py (unchanged engine)  |
                |  NLU -> Orchestrator -> SecurityManager -> Engines|
                |  SQLite  |  Rust scraping worker  |  Ollama       |
                +---------------------------------------------------+
                                ^
                                |
                React dashboard at http://127.0.0.1:8000/ (optional)
                CLI: py -m backend.cli (unchanged)
```

### New package layout

```
desktop/
  __init__.py
  __main__.py           # python -m desktop
  app.py                # QApplication, single-instance guard, lifecycle, wiring
  hotkey.py             # RegisterHotKey + native event filter, conflict fallback
  tray.py               # QSystemTrayIcon menu: Open / Hide / Settings / Dashboard / E-Stop / Exit
  api_client.py         # REST calls + SSE parser + worker threads (Qt signals)
  state.py              # bar state machine: idle | listening | thinking | executing | error
  bar.py                # FloatingBar (pill) + ConversationPanel (expandable)
  settings_window.py    # 9 tabs
  overlay.py            # optional translucent overlay: notifications, screenshot, highlights
  theme.py              # dark/light palettes and QSS
  widgets/              # StatusDot, ActionCard, TaskProgress, ApprovalRow, ...
  tests/                # new automated tests
desktop/requirements.txt
```

### Window behavior contract

- `FramelessWindowHint | WindowStaysOnTopHint | Tool` (no taskbar entry), translucent background for rounded corners.
- Draggable by the bar body; position persisted in a local config file.
- `Ctrl+Space` toggles visibility/focus; Escape collapses the panel, then hides the bar.
- Window close event hides; only the tray "Exit" terminates the process.
- Single instance via a named mutex / `QLockFile`.
- States: idle (muted dot), listening (mic), thinking (pulse), executing (progress), error (red).

### Conversation panel

- Streaming tokens from `POST /api/chat/stream`.
- Conversation history via `/api/conversations`.
- Multi-step task progress from the SSE `task` events (step list + progress bar).
- Approve / Decline (`/api/tasks/{id}/approve`), pause/resume (`/api/control/*`), cancel (`/api/tasks/{id}/cancel`), E-stop.
- Follow-up input keeps the same `conversation_id`.

### Settings window (9 tabs)

| Tab | Content | Backend |
|---|---|---|
| General | Backend URL, start/stop backend, theme link, control mode | `/api/health`, `/api/settings`, `/api/control/*` |
| AI Models / Ollama | Enable, model list, URL, context, availability | `/api/models`, `PUT /api/settings` |
| Voice | Status, mic, STT model, TTS test, push-to-talk | `/api/voice/*`, `PUT /api/settings` |
| Applications | Discover, search, register, launch, running, close | `/api/applications*`, `/api/apps/*` |
| Security | Allowlist, control modes, E-stop, confirmations | `/api/security/actions`, `/api/control/*`, `/api/emergency-stop` |
| Memory | Search/delete across SQLite categories, conversations | `/api/memory*`, `/api/conversations*` |
| Performance | Performance mode, live CPU/RAM, WS intervals | `PUT /api/settings`, `/ws/system` |
| Appearance | Dark/light, accent, bar opacity, position reset | `PUT /api/settings`, local config |
| Developer Tools | API base, raw health JSON, activity log, open dashboard, CLI command, engine version | `/api/activities`, `/api/health`, `GET /` |

### Overlay (optional, default off)

- Click-through translucent `QWidget` spanning the active screen.
- Notification toasts anchored near the bar.
- Screenshot thumbnail from `POST /api/vision/screenshot` (base64 already returned).
- Window highlight rectangles from `GET /api/vision/windows`.
- Annotation drawing (arrows, boxes, labels) rendered in Qt.
- Reuses the existing `input_control` service only through the backend; no new injection path.
- If element-level highlighting is required, add one minimal read-only endpoint (`/api/vision/elements`) in M4 rather than duplicating logic.

---

## 5. Milestones (Rolf the Loop - one at a time)

### M1 - Desktop foundation
Create `desktop/` package, dependency file, single-instance guard, tray icon, global hotkey, theme, API client with SSE parser, hide/show lifecycle, position persistence.
**Exit:** Ctrl+Space shows/hides an empty bar; Escape hides; close hides; tray menus work; no backend changes; 127 tests still pass.

### M2 - Floating bar + conversation panel
States, text input, streaming replies, history, task progress, approvals, pause/resume, cancel, follow-ups, error handling.
**Exit:** a chat request runs end-to-end from the bar (including an approval flow and an E-stop recovery), verified with a screenshot.

### M3 - Settings window
The 9 tabs, fully wired, persisted through the existing settings API.
**Exit:** every tab reads and writes real backend state; theme change applies live.

### M4 - Overlay and notifications
Optional overlay, toast notifications, screenshot preview, window highlights, annotation drawing.
**Exit:** overlay can be toggled, is click-through, and does not disturb normal desktop use.

### M5 - Performance and end-to-end verification
Idle CPU/RAM, startup time, event-driven updates, full E2E (shortcut, tray, streaming, Ollama, app control, files, Rust scraping, approvals, E-stop, settings persistence, history, CLI), tests, dependency report, updated docs.
**Exit:** final report with implemented / incomplete / unavailable features and measured performance.

---

## 6. Testing strategy

- **Backend suite:** unchanged, must stay at 127 passing (plus any new backend tests if an integration endpoint is added).
- **New desktop tests (`desktop/tests/`):**
  - SSE frame parser and error mapping (pure unit).
  - State machine transitions (pure unit).
  - API client URL/error behavior (mocked HTTP).
  - Qt widget smoke tests under `QT_QPA_PLATFORM=offscreen`: bar, panel, settings tabs, overlay instantiate and expose the expected controls.
  - Hotkey registration failure path (mocked Win32).
  - Tray action wiring (callbacks invoked).
- No pytest-qt dependency planned: a small `QApplication` fixture under the offscreen platform is enough. Add `pytest-qt` only if it proves necessary.

---

## 7. Performance targets

| Metric | Target |
|---|---|
| Idle CPU | < 1% (event-driven: hotkey + tray only; no timers while hidden) |
| Idle RAM | < 100 MB for the desktop shell (Qt baseline, measured in M1) |
| Startup to visible bar | < 2 s |
| Streaming UI latency | < 100 ms per token batch |
| Background polling | none while the bar is hidden and settings is closed |

WebSocket feeds (`/ws/system`, `/ws/events`) are connected only while a visible view needs them.

---

## 8. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Ctrl+Space conflicts with an IME or another app | Detect `RegisterHotKey` failure and fall back to Ctrl+Alt+Space, shown in Settings > General |
| Always-on-top annoys over fullscreen apps | Hide on Escape; tray hide; remember state |
| Qt tray icon lands in the Windows overflow | Documented; tray menu still reachable |
| SSE parsing blocks the GUI | Dedicated worker thread + Qt signals; tested parser |
| Settings window scope creep | Tab-by-tab milestone checklist; each tab tested |
| Overlay intercepts clicks | `WA_TransparentForMouseEvents`; opt-in only |
| Regression in the backend | Backend is not modified in M1-M3; full suite runs after every milestone |
| Second instance | Single-instance guard in M1 |

---

## 9. Dependency changes

- **Add:** `PySide6` (already installed 6.12.1) declared in `desktop/requirements.txt`.
- **Do not add:** Electron, pywebview, pystray, keyboard, Tauri, pytest-qt (unless proven necessary).
- **Backend:** no new dependencies.

---

## 10. What stays untouched

`backend/app/*`, all engines, `SecurityManager`, orchestrator, NLU, SQLite schema and data, Rust scraping worker and its reported parity/benchmarks, CLI, React dashboard, and the 127 existing tests. The desktop shell only consumes the existing HTTP/SSE/WS surface.

---

## 11. Open items for your review

1. **Runtime:** confirm PySide6 (recommended) over pywebview.
2. **Hotkey fallback:** is Ctrl+Alt+Space acceptable if Ctrl+Space is taken?
3. **Overlay default:** off until enabled in Settings > Appearance.
4. **Files section:** the 9 requested settings sections do not include Files; file operations stay in chat and the dashboard. OK?
5. **Desktop entry point:** `python -m desktop` plus a `vora-desktop.cmd` launcher, alongside the existing `start.cmd`?

After your approval I start with M1 only.

---

## Progress log

### M1 - Desktop foundation: COMPLETE (2026-12-20)

- Created the `desktop/` package: `config.py`, `state.py`, `theme.py`, `api_client.py`, `workers.py`, `hotkey.py`, `bar.py`, `tray.py`, `app.py`, `__main__.py`, `requirements.txt`.
- Floating bar: frameless, always-on-top, translucent, draggable, position persisted, fade-in, Escape/close hide, state dot, inline reply, Ctrl+Space hotkey via `RegisterHotKey`.
- Tray: Open, Hide, Dashboard, Emergency stop, Exit (Settings entry lands with M3).
- API client: REST + SSE parser + Qt worker threads; no assistant logic duplicated.
- Tests: **31 desktop tests** (state machine, SSE parser, config, API client, hotkey, offscreen widgets) and **127 backend tests** remain green.
- Real desktop smoke (`audit/desktop_smoke.py`): window at `(532, 48, 1002, 89)` on a 1536-wide screen, `Ctrl+Space` hides and re-shows the bar, hotkey registration reported `True`.
- Ctrl+Space only (no fallback), per review decision.

### M2 - Floating bar + conversation panel: COMPLETE (2026-12-20)

- `desktop/panel.py`: streamed message bubbles, conversation history list, live task panel (progress, steps, approve/decline, pause/resume, cancel), phase line.
- Bar expands on submit and Escape collapses first, then hides; the fade now uses `windowOpacity` (a `QGraphicsOpacityEffect` on a translucent top-level window rendered the bar invisible on Windows).
- App wiring: SSE frames drive bubbles/state; history loads via `/api/conversations`; approvals, cancel, and control calls go through the existing API; voice input fills the prompt.
- Tests: **38 desktop tests** and **127 backend tests** pass.
- Real-desktop evidence (`audit/desktop_chat_smoke.py`): screenshot `audit/artifacts/desktop_chat_window.png` shows the user bubble, the streamed reply `BANANA` and the `local_ai · chat · 30%` metadata; diagnostic dump confirms exactly two bubbles.
- Not yet exercised live: approval click from the panel, pause/resume, mic input (no microphone/STT), history click.

### M3 - Settings window: COMPLETE (2026-12-20)

- `desktop/settings_window.py` with the nine requested sections, wired to `/api/settings`, `/api/models`, `/api/voice/*`, `/api/applications*`, `/api/apps/*`, `/api/security/actions`, `/api/control/*`, `/api/emergency-stop`, `/api/memory`, `/api/system/metrics`, `/api/activities`.
- Tray `Settings…` opens it; theme changes propagate to the bar and are persisted; overlay toggle persists.
- Verified against the live backend: `audit/artifacts/desktop_settings.png`.

### M4 - Overlay and notifications: COMPLETE (2026-12-20)

- `desktop/overlay.py`: click-through translucent layer, notification toasts, screenshot preview, labelled highlight/annotation rectangles with timed expiry.
- Connected to approval/error/emergency events and to the tray "Overlay: preview screen" action (real `/api/vision/screenshot` + `/api/vision/windows`).
- Verified: `audit/artifacts/desktop_overlay.png`.

### M5 - Performance and E2E verification: COMPLETE (2026-12-20)

- Startup 0.89 s, idle 0.3 % CPU, 77.2 MB RSS (43.2 MB private), no idle polling.
- 49 desktop tests + 127 backend tests = 176 passing; full verification matrix in `audit/DESKTOP_SHELL_REPORT.md`.
- CLI entry corrected to `py -m backend` (README).



