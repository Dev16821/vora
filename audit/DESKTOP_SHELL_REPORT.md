# VORA Desktop Shell Report

**Date:** 2026-12-20
**Plan:** `audit/DESKTOP_MIGRATION_PLAN.md`
**Status:** M1-M5 complete for the scoped milestones. Backend untouched.

---

## 1. What was built

A native PySide6 desktop shell around the existing VORA backend:

- **Floating command bar** - frameless, always-on-top, translucent, draggable, position persisted, fade-in.
- **Global hotkey** - Ctrl+Space via Win32 `RegisterHotKey` (no fallback, per review decision).
- **Expandable conversation panel** - streamed replies, conversation history, live task progress, approve/decline, pause/resume, cancel, follow-up input, error bubbles, phase/status line.
- **Settings window** - nine sections: General, AI Models/Ollama, Voice, Applications, Security, Memory, Performance, Appearance, Developer Tools.
- **Optional overlay** - click-through notifications, screenshot preview and labelled highlight rectangles/annotations.
- **System tray** - Open, Hide, Settings, Open dashboard, Overlay preview, Emergency stop, Exit.
- **Lifecycle** - single-instance lock, close hides, Escape collapses then hides, tray Exit terminates.

The React web dashboard (`http://127.0.0.1:8000`), the CLI and every backend service remain available.

## 2. Architecture

```
Ctrl+Space ──► FloatingBar (PySide6, always-on-top, frameless)
                 │  submit
                 ▼
            ChatStreamWorker (QThread) ── SSE ──► FastAPI /api/chat/stream
                 │  frames                              │
                 ▼                                      ▼
        ConversationPanel                     Orchestrator → NLU → SecurityManager
        ├─ message bubbles                              │
        ├─ history list                     ┌───────────┴───────────┐
        ├─ TaskPanel (approve/cancel)        ▼                       ▼
        └─ phase/status                 Python engines          Rust scraping worker
                 │                                              (vora-scrape.exe)
                 ▼
        SettingsWindow ── REST ──► /api/settings, /api/models, /api/voice/*,
                                   /api/applications*, /api/security/actions,
                                   /api/memory, /api/system/metrics ...

        OverlayWindow (click-through) ── notifications, screenshot preview, highlights
        VoraTray ── open/hide/settings/dashboard/overlay/emergency/exit
```

The desktop shell is a **client only**: no NLU, orchestration, security or persistence logic is duplicated.

## 3. Dependencies

| Change | Detail |
|---|---|
| Added | `PySide6>=6.6` (already installed: 6.12.1 / Qt 6.12.1), declared in `desktop/requirements.txt` |
| Added | `requests` for the API client (already a backend dependency) |
| Not added | Electron, pywebview/WebView2 shell, pystray, keyboard, Tauri, pytest-qt |
| Backend | no new dependencies |

## 4. Tests

| Suite | Result |
|---|---|
| `py -m pytest desktop/tests -q` | **49 passed** |
| `py -m pytest backend/tests -q` | **127 passed** |
| Total | **176 passed** |

Desktop tests cover: state machine, SSE parser, config persistence, API client errors/stream parsing, hotkey registration, tray icon, offscreen widgets (bar, panel, task panel, history), settings window (9 tabs, no save-on-populate, real saves, theme sync, overlay toggle, memory search), overlay painting/expiry, and stream-frame wiring.

## 5. Performance (measured)

`py audit/desktop_perf.py`:

| Metric | Measured | Target |
|---|---:|---|
| Startup to visible window | **0.89 s** | < 2 s |
| Idle CPU over 10 s | **0.3 %** | < 1 % |
| RSS | **77.2 MB** | < 100 MB |
| Private memory | **43.2 MB** | - |
| Threads / handles | 11 / 397 | - |
| Background polling while idle | none (hotkey + tray only) | none |

The backend remains separately measured at ~69-82 MB RSS and ~0.3 % idle CPU. No Electron or WebView2 process tree is involved.

## 6. End-to-end verification

| Check | Result | Evidence |
|---|---|---|
| Global shortcut Ctrl+Space | **PASS** | `audit/desktop_smoke.py`: hides and re-shows the bar; registration `True` |
| Window behavior (close hides, Escape collapses/hides, toggle) | **PASS** | widget tests + real smoke |
| Bar renders (not transparent) | **PASS** | `audit/artifacts/desktop_chat_window.png` |
| Chat streaming + Ollama | **PASS** | streamed `BANANA`, meta `local_ai · chat · 30%` |
| Conversation history | **PASS** | API + panel tests; live list loaded in settings |
| Task progress / approvals | **PASS** | backend E2E (`awaiting_approval` → approve → completed); panel unit tests |
| Pause / resume / cancel | **PASS** | wired to `/api/control/*` and `/api/tasks/{id}/cancel`; unit-tested signals |
| Emergency stop | **PASS** | API E2E + tray/overlay notifications |
| Application launching/closing | **PASS** | Calculator launch/close verified through the API |
| File operations | **PASS** | backend tests (search/open/rename/move/copy/delete/organize) |
| Rust scraping worker | **PASS** | parity harness (1,105 cases) + live scrape |
| Settings persistence | **PASS** | `PUT/GET /api/settings` round-trip; settings window saves verified in tests |
| Tray integration | **PASS** | system tray available; 7 menu actions; `Open VORA` signal fires |
| Settings window renders live data | **PASS** | `audit/artifacts/desktop_settings.png` |
| Overlay renders | **PASS** | `audit/artifacts/desktop_overlay.png` |
| CLI | **PASS** | `py -m backend` banner/help/exit (README corrected from `backend.cli`) |

## 7. Implemented / incomplete / unavailable

### Implemented
- Floating bar with all five states, drag, persisted position, themes, fade.
- Ctrl+Space global hotkey, tray menu and notifications.
- Expandable panel: streaming, history, task progress, approvals, pause/resume, cancel, follow-ups, errors.
- Nine-section settings window wired to live endpoints.
- Optional click-through overlay with notifications, screenshot preview, highlights/annotations.
- Single instance, hide-on-close, Escape behavior, graceful exit.
- Diagnostics: `--smoke`, `--smoke-prompt`, perf/visual/smoke scripts.

### Incomplete / not exercised live
- Microphone transcription (no mic or STT model on this machine); the button is wired and errors honestly.
- Approval, history and pause/resume clicks were verified by tests and API, not by a human clicking in the native window.
- Tray menu clicks were verified programmatically (signals), not by a person.
- Overlay annotations are display-only; there is no interactive drawing tool.
- No installer, code signing or auto-update; the shell runs from source.
- Ctrl+Space has no fallback if another app owns it (explicit decision); the tray remains usable.

### Unavailable on this machine
- OCR (Tesseract binary missing).
- Speech-to-text (Vosk/whisper model missing) and microphone capture.
- Keyboard/mouse injection UI (intentionally not exposed in the web or desktop UI).

## 8. How to run

```powershell
py -m desktop            # floating bar (backend expected on :8000)
. .\activate.ps1         # then: vora-desktop, vora-start, vora-open, vora-cli, ...
py -m uvicorn backend.app.main:app --port 8000   # backend + web dashboard
py -m backend            # headless CLI
```

Diagnostics:

```powershell
py audit/desktop_smoke.py
py audit/desktop_chat_smoke.py
py audit/desktop_visual_smoke.py
py audit/desktop_perf.py
```
