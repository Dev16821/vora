# VORA Feature Inventory

**As of:** 2026-12-20 · **Backend:** FastAPI + SQLite · **UI:** React SPA (`frontend/`) · **Headless:** terminal CLI

Legend: **WORKING** = integrated and exercised by tests and/or a live run · **NOT EXERCISED** = wired but not exercised here (privacy, hardware or missing optional dependency) · **API/ENGINE ONLY** = implemented but deliberately not exposed in the UI · **ISOLATED** = reachable only from tests or a standalone script · **OPTIONAL** = needs an extra package/binary.

---

## 1. Entry points

| Entry point | Command | Role |
|---|---|---|
| Web application | `py -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000` | Primary interface + API (serves `frontend/dist`) |
| Terminal CLI | `py main.py` or `py -m backend.cli` | Headless in-process interface |
| Terminal activation | `. .\activate.ps1` (auto via profile in this folder) | `vora`, `vora-start/stop/status/open/cli` |
| Double-click launcher | `start.cmd` | Starts backend if needed and opens the UI |
| Standalone scraper | `py backend/web_scrapping/scrape_web.py` | **ISOLATED** interactive scraping script |

`backend/app/main.py` exposes **50 HTTP routes + 2 WebSockets**. The root `main.py` only launches the CLI (`backend.cli.main`).

---

## 2. Web UI screens (11) and what they call

| Screen | Feature | Backend |
|---|---|---|
| **Chat** | Streaming conversation, conversation rail (load/delete), intent + confidence, approval panel, cancel task | `/api/chat/stream`, `/api/conversations*`, `/api/tasks/*` |
| **Overview** | Live CPU/RAM/disk/battery, network, active window, control modes, E-stop, pending approvals, recent activity | `/ws/system`, `/api/system/*`, `/api/control/*`, `/api/emergency-stop`, `/api/activities`, `/api/tasks` |
| **Applications** | Discovered apps, search, refresh, register, launch, running processes, graceful/force close | `/api/applications*`, `/api/apps/*` |
| **System Monitor** | Live metrics + sparklines, open windows, active window, desktop screenshot preview, OCR toggle | `/ws/system`, `/api/vision/windows`, `/api/vision/screenshot` |
| **Files** | Search, open, rename/move/copy, new folder, delete (Recycle Bin first), organize preview + exact-plan execution | `/api/files/*` |
| **Activity** | Live event feed (WebSocket), filter, search, refresh | `/api/activities`, `/ws/events` |
| **Documents** | List generated documents, generate TXT/DOCX/PDF in fast/AI/research mode | `/api/docs/list`, `/api/docs/generate` |
| **Web** | Connectivity, open URL, scrape & inspect, save to local registry | `/api/web/status`, `/api/web/open`, `/api/web/scrape` |
| **Voice** | Real backend status, push-to-talk transcription, text-to-speech | `/api/voice/status`, `/api/voice/transcribe`, `/api/voice/speak` |
| **Security** | Control modes, E-stop/resume, allowlist viewer, SQLite memory search/delete, security events | `/api/security/actions`, `/api/control/*`, `/api/memory*`, `/api/emergency-stop` |
| **Settings** | Ollama on/off/model/URL/context, behavior toggles, output dir, voice, theme, API base URL | `/api/settings`, `/api/models`, `/api/health` |

Shell: hash router, collapsible sidebar, pending-approval badge, E-stop/resume banner, toasts, dark/light theme persisted through the backend, performance-mode-driven update cadence.

---

## 3. Capability inventory

### 3.1 Natural language and orchestration (WORKING)
| Feature | Implementation |
|---|---|
| Intent recognition, 18 action intents + 3 conversational intents | `backend/app/nlu.py` (`HybridNLU`), 23 µs median per parse |
| Multi-step compound plans ("x and then y") | `nlu.py` |
| Optional local-AI plan fallback | `local_ai.generate_action_plan`; every step is validated against the allowlist |
| Task orchestration, step execution, approval pause/resume, cancel | `backend/app/orchestrator.py` |
| Approval inbox (list/get/approve/cancel) | `/api/tasks*`, Chat screen |
| Emergency stop / resume, control modes (start/pause/stop) | `security.py` + `/api/emergency-stop`, `/api/control/*` |
| Conversation persistence | `/api/conversations*`, `messages`/`conversations` tables |
| Streaming responses (SSE) | `/api/chat/stream` → Chat tokens |

### 3.2 Local AI / Ollama (WORKING)
| Feature | Status |
|---|---|
| Service auto-start on app launch, managed stop on shutdown | WORKING (`backend/engines/ollama_service.py`, PID file) |
| Availability + model listing | WORKING (`/api/models`, cached in `/api/health`) |
| Text generation for questions | WORKING (verified live) |
| Token streaming | WORKING (verified live) |
| Action-plan generation | WORKING |
| Auto-fallback to an installed model when the configured one is missing | WORKING |
| `offline_only` refuses non-local Ollama URLs | WORKING |
| Model unload (`unload_model`) | ISOLATED (test only) |

### 3.3 Application management (WORKING)
Discovery from registry App Paths, uninstall entries, Start Menu shortcuts, PATH executables and UWP/Start apps (60 s cache); search; refresh; custom registration with aliases; launch with verification; running processes/windows; graceful or confirmed force close by PID; default-browser resolution; protected system processes refused. Verified live with Calculator (launch verified, close verified `process_exited`).

### 3.4 Files (WORKING)
Search with extension/query filters, open, create directory, rename, move, copy, delete to Recycle Bin when available, non-destructive organize preview and one-shot execution of the reviewed plan. Protected system paths are refused for writes.

### 3.5 System and vision
| Feature | Status |
|---|---|
| CPU/RAM/disk/network/battery metrics (REST + WebSocket) | WORKING |
| Active foreground window | WORKING |
| Visible window enumeration | WORKING |
| Activity event stream (`/ws/events`) | WORKING |
| Desktop screenshot (mss/Pillow) with inline PNG preview | NOT EXERCISED in the browser (code path wired; skipped to avoid capturing private desktop content) |
| OCR (`pytesseract` + Tesseract binary) | OPTIONAL - not installed here |
| UI element inspection (`inspect_ui_elements`) | ISOLATED (test only) |
| Keyboard/mouse injection (`/api/vision/input`, `input_control`) | API/ENGINE ONLY - intentionally absent from the web UI; reachable via CLI natural language with confirmation |

### 3.6 Voice
| Feature | Status |
|---|---|
| Backend status (STT/TTS/mics) | WORKING (here: STT none, TTS windows_sapi, 0 mics) |
| Text-to-speech | WORKING (Windows SAPI) |
| Speech-to-text | OPTIONAL - needs `vosk` + model or whisper.cpp; no microphone in this environment |
| Push-to-talk capture | OPTIONAL (`sounddevice`/`pyaudio`) |

### 3.7 Documents (WORKING)
Generate TXT/DOCX/PDF in fast/AI/research mode (AI uses Ollama with graceful fallback; research uses scraping + saved sources), list generated documents. Output directory is a live setting.

### 3.8 Web (WORKING, Rust engine)
Connectivity probe, open URL in the default browser, scrape + clean + summarize, save to JSONL registry, list saved scrapes (CLI). Fetching/parsing/storage run in the Rust engine (`backend/web_scrapping/rust/vora-scrape`) through a JSON subprocess worker; Python keeps only the API facades and input validation.

### 3.9 Persistence and memory (WORKING)
SQLite (`backend/data/vora.db`, WAL) with conversations, messages, websites, apps, preferences/settings, documents, task history and the activity log. Memory search/delete spans all categories in the Security screen. Task history is persisted and searchable but not rehydrated as active tasks after a restart.

### 3.10 Security (WORKING)
Central allowlist with 20 specs: 18 executable actions + permanently **blocked** `shell_exec` and `run_command`. Per-action parameter validation, path protection, URL validation, app-name validation, CONFIRM gates, emergency stop checked before every action, paused control mode enforced in both REST and the orchestrator. No arbitrary LLM-generated shell command can execute.

### 3.11 Activity logging (WORKING)
Every meaningful operation is recorded to `activity_log` and streamed to the UI: chat/intent, app search/launch/close (with verification), file operations, scraping, control changes, approvals, security events, Ollama service lifecycle.

### 3.12 Computer use (WORKING)
- Desktop perception: screen geometry, DPI scale, active window, window list, on-demand screenshot.
- Semantic UI element discovery through Windows UI Automation (names, control types, ids, bounds) with duplicate/nested node collapsing and a Win32 fallback.
- Element-targeted click, typing and shortcuts through the existing input engine, with cancellation and post-step verification.
- Planner for WhatsApp message instructions; executor with a single-use send token (prepare -> approval -> send).
- API `/api/computer/observe|elements|plan|execute|send|status`; allowlisted `computer_prepare` (SAFE) and `computer_send` (CONFIRM); chat/NLU intent wired to the orchestrator's approval gate.
- Verified live: WhatsApp typing, ambiguous-contact stop, prepare to the approval gate, and an approved send with outgoing-bubble verification.

---

## 4. Terminal CLI (`backend/cli.py`)

Explicit commands: `open`, `close`, `show running applications`, `list applications`, `refresh applications`, `scrape <url>`, `list scrapes`, `llm status`, `llm model <name>`, `ask <prompt>`, `help`, `exit`.

Anything else is routed through `HybridNLU` (deterministic rules only; no AI-to-action fallback) to the same engines and 18 security handlers, with `[y/N]` approval for CONFIRM actions. It runs **in-process**, not through the HTTP API.

---

## 5. Isolated services and components

| Component | Why it is isolated |
|---|---|
| `input_control` keyboard/mouse | Exposed only as `/api/vision/input`; no UI surface by design; never injected in this environment |
| OCR (`_run_local_ocr`) | Requires `pytesseract` + Tesseract binary, not installed |
| Voice STT / mic capture | Requires `vosk`/whisper.cpp model and a microphone; absent |
| `local_ai.unload_model` | No production caller (test only) |
| `desktop_vision.inspect_ui_elements` | No API route (test only) |
| `file_manager.get_metadata` | No API route (test only) |
| `system_monitor.reset_caches` | Test utility |
| `scrapper.scrape_from_web` | Only the standalone `scrape_web.py` and tests; the app uses `_fetch_clean_html` |
| `backend/web_scrapping/scrape_web.py` | Standalone interactive script, not imported by the app |
| Terminal CLI | Separate front end that bypasses HTTP and talks to engines directly |
| `task_history` rehydration | History is stored and searchable via memory, but not restored as active tasks |
| `activity_events` table | Legacy empty table; no code reads or writes it |
| `voice_push_to_talk` setting | Stored only; the voice engine is push-to-talk by design |

### Optional dependencies (graceful fallback when absent)
`reportlab` (PDF layout), `mss` (faster screenshots), `pytesseract` + Tesseract (OCR), `opencv-python`/`numpy` (OCR preprocessing), `uiautomation` (UI inspection), `sounddevice`/`pyaudio` (mic), `vosk` (STT), `pyttsx3` (alternate TTS). Required runtime packages are listed in `backend/requirements.txt`.

---

## 6. Verification snapshot

- `py -m pytest backend/tests -q` → **179 passed, 1 skipped**
- `py -m pytest desktop/tests -q` → **49 passed**
- Live computer use: WhatsApp prepare to the approval gate, approved send verified in the chat
- Browser: all 11 dashboard routes render real data with zero console errors
- Idle backend: ~69 MB RAM, ~0.3 % CPU; cached `/api/health` 3 ms; warm application list 7 ms
