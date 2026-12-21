# VORA — Project Overview & Complete Repository Inventory

**Audit Scope:** Architecture & Repository Inventory (Agent 1)  
**Repository Root:** `c:\Users\Deviprasad\Desktop\projects\VORA`  
**Audit Method:** Direct static inspection of source files, configurations, empty/generated directories, and read-only SQLite schema inspection of `backend/data/vora.db`. Runtime test execution and live Windows verification are delegated to Agents 4, 5, and 6 (`NOT VERIFIED` in this document where runtime behavior is not executed here).

---

## 1. Executive Summary: Documented vs. Observed Architecture

`README.md` (lines 1–67) describes VORA as a **frontend-only UI prototype** containing *"no backend, model inference, or OS automation — all data is deterministic sample content in `src/lib/mock.ts`"* and notes *"Wrapping in Tauri 2"* as an integration instruction.

**Observed repository reality differs substantially from `README.md`:**
1. **A full Python/FastAPI backend exists** in `backend/` (`backend/app/*`, `backend/engines/*`, `backend/tests/*`) with SQLite persistence (`backend/data/vora.db`), a rule-based 18-intent NLU + optional Ollama client (`nlu.py`, `local_ai.py`), security allowlist/emergency-stop gating (`security.py`), task orchestration (`orchestrator.py`), and Windows OS engines (`app_control.py`, `desktop_vision.py`, `input_control.py`, `system_monitor.py`, `file_manager.py`, `doc_gen.py`, `voice_engine.py`, `web_bridge.py`).
2. **The frontend has been partially wired to the FastAPI backend**: `frontend/src/lib/mock.ts` was cleared to empty/zeroed exports, and `frontend/src/lib/api.ts` + `frontend/src/state/AppContext.tsx` connect to `/api/*` and `/ws/system`. However, legacy OpenAI/RAG prototype API scaffolding (`frontend/src/lib/api/endpoints.ts`, `mockFallback.ts`, `api/types.ts`) remains alongside the active `api.ts` client, and several workspaces (`Library`, `Explain`, `Automations`, `Overview` quick actions, `Chat` conversation history rail, `NotificationsPanel`) remain disconnected from real backend endpoints or rely on empty `mock.ts` arrays.
3. **No desktop wrapper exists in the repository**: Despite `README.md` (lines 46–50), `frontend/src/screens/Settings.tsx` (line 522: `'Tauri 2 + Rust'`), and CORS origins in `backend/app/main.py` (lines 328–330: `tauri://localhost`), there is **no `src-tauri/` directory, no `Cargo.toml`, no `tauri.conf.json`, and no Electron wrapper**. The app currently runs only as a browser SPA served by Vite (`localhost:3000`) proxying to a manually started FastAPI server (`localhost:8000`).

---

## 2. Repository Directory Tree

Excludes `frontend/node_modules/`, `backend/**/__pycache__/`, and `frontend/.vite/` internals; generated/cache directories are noted inline.

```text
VORA/
├── README.md                                  # Outdated UI-prototype documentation (51 lines)
├── .pytest_cache/                             # Pytest metadata cache (generated)
├── backend/
│   ├── requirements.txt                       # Python dependency manifest (17 lines)
│   ├── app/
│   │   ├── __init__.py                        # Package marker (1 line)
│   │   ├── db.py                              # SQLite Database persistence class (729 lines)
│   │   ├── main.py                            # FastAPI app factory, REST + WS routes (896 lines)
│   │   ├── models.py                          # Pydantic v2 schemas & enums (359 lines)
│   │   ├── nlu.py                             # HybridNLU 18-intent classifier (519 lines)
│   │   ├── orchestrator.py                    # TaskOrchestrator execution/approval engine (210 lines)
│   │   └── security.py                        # SecurityManager allowlist & emergency stop (337 lines)
│   ├── data/
│   │   └── vora.db                            # Live SQLite database (143,360 bytes, 9 tables)
│   ├── engines/
│   │   ├── app_control.py                     # Windows app discovery, launch, verify, close (677 lines)
│   │   ├── desktop_vision.py                  # Screenshot, optional Tesseract OCR, Win32/UIA windows (280 lines)
│   │   ├── doc_gen.py                         # PDF/DOCX/TXT document generator (431 lines)
│   │   ├── file_manager.py                    # File CRUD, search, extension organizer (404 lines)
│   │   ├── input_control.py                   # Win32 ctypes mouse/keyboard input control (327 lines)
│   │   ├── local_ai.py                        # Local Ollama HTTP client (247 lines)
│   │   ├── system_monitor.py                  # On-demand CPU/RAM/disk/net/battery/active-window (150 lines)
│   │   ├── voice_engine.py                    # Offline STT (Vosk/whisper.cpp) & TTS (SAPI/pyttsx3/Piper) (381 lines)
│   │   └── web_bridge.py                      # Connectivity check, browser open, HTML scrape (200 lines)
│   ├── file_creation/
│   │   └── choice.py                          # 1-line comment stub (orphan)
│   ├── machine_learning/                      # Empty directory (0 files)
│   ├── tests/
│   │   ├── test_ai_doc_engines.py             # Unit tests: local_ai, web_bridge, doc_gen, voice_engine (267 lines)
│   │   ├── test_core.py                       # Unit/API tests: db, security, nlu, orchestrator, FastAPI (258 lines)
│   │   ├── test_os_engines.py                 # Unit tests: file_manager, app_control, desktop_vision, input_control (181 lines)
│   │   ├── test_phase1_apps.py                # Phase 1 tests: Windows app discovery/launch/activity API (237 lines)
│   │   └── test_phase2_system_monitor.py      # Phase 2 tests: system_monitor schema & deltas (87 lines)
│   └── web_scrapping/
│       ├── internet_connection.py             # HTTP connectivity probe to Google/Cloudflare (40 lines)
│       ├── scrape_web.py                      # Standalone CLI scraper entrypoint (40 lines)
│       ├── scrapper.py                        # URL validation, login-page guard, BeautifulSoup parser (124 lines)
│       ├── storage.py                         # Thread-safe JSONL reader/writer for scraped_data.json (88 lines)
│       ├── scraped_data.json                  # Stored JSONL scrape data (15,382 bytes)
│       └── webscrapping.md                    # Documentation for standalone web scraper (118 lines)
└── frontend/
    ├── index.html                             # HTML shell + Google Fonts Inter links (17 lines)
    ├── package.json                           # NPM manifest & Vite scripts (26 lines)
    ├── package-lock.json                      # Locked npm dependency tree (2,817 lines)
    ├── postcss.config.js                      # PostCSS plugins: tailwindcss, autoprefixer (6 lines)
    ├── tailwind.config.ts                     # Design tokens palette, typography, radii (62 lines)
    ├── tsconfig.json                          # TypeScript compiler config (strict: true, noEmit) (20 lines)
    ├── tsconfig.tsbuildinfo                   # TypeScript incremental build cache (1 line)
    ├── vite.config.ts                         # Vite dev server (port 3000) & /api, /ws proxy (30 lines)
    ├── dist/                                  # Pre-built production bundle (generated)
    ├── public/                                # Empty directory (0 files)
    └── src/
        ├── main.tsx                           # ReactDOM root mount (5 lines)
        ├── App.tsx                            # Shell, hash router switch, global keybindings (167 lines)
        ├── styles/globals.css                 # Tailwind directives, CSS vars, perf-efficiency rules (265 lines)
        ├── state/AppContext.tsx               # Global React Context + health/WS/tasks/control state (609 lines)
        ├── lib/
        │   ├── api.ts                         # Active VORA REST/WS client + re-export of ./api/index (567 lines)
        │   ├── api/
        │   │   ├── index.ts                   # Legacy barrel re-export (59 lines)
        │   │   ├── config.ts                  # localStorage base URL & backendMode ('auto'|'live'|'mock') (78 lines)
        │   │   ├── client.ts                  # fetch() wrapper `request` + `sseStream` generator (300 lines)
        │   │   ├── endpoints.ts               # Legacy OpenAI/RAG endpoints (/v1/*) — mostly unused (242 lines)
        │   │   ├── mockFallback.ts            # Offline fallback helpers for legacy endpoints.ts (148 lines)
        │   │   └── types.ts                   # `ApiError` + legacy OpenAI/RAG interfaces (206 lines)
        │   ├── focusSearch.ts                 # `vora:focus-search` CustomEvent hook (17 lines)
        │   ├── mock.ts                        # Cleared/zeroed mock data exports (127 lines)
        │   ├── router.tsx                     # Minimal window.location.hash router (24 lines)
        │   └── types.ts                       # UI domain TypeScript interfaces (268 lines)
        ├── components/
        │   ├── layout/                        # Empty directory (0 files)
        │   ├── ui/                            # Empty directory (0 files)
        │   ├── charts.tsx                     # Hand-rolled SVG Sparkline, MiniBars, Donut, DualSpark (212 lines)
        │   ├── layout.tsx                     # LogoMark, Sidebar, TopBar, NotificationsPanel, ToastHost, HaltedBanner (487 lines)
        │   ├── Markdown.tsx                   # Custom markdown/code/math/diagram renderer (329 lines)
        │   ├── overlays.tsx                   # CommandPalette (Ctrl+K), ShortcutsOverlay (?), SHORTCUTS (344 lines)
        │   └── ui.tsx                         # Primitive UI components (Button, Badge, Card, Modal, etc.) (537 lines)
        └── screens/                           # 14 lazy/eager screen modules (15 hash routes; chat & learn share Chat.tsx)
            ├── Activity.tsx                   # Activity timeline + task history (225 lines)
            ├── Apps.tsx                       # App launcher, running processes, mock profiles (431 lines)
            ├── Automations.tsx                # Workflows & live task step viewer (326 lines)
            ├── Chat.tsx                       # Chat (#/chat) & Learning (#/learn) workspace (780 lines)
            ├── Explain.tsx                    # Lecture/whiteboard playback prototype (254 lines)
            ├── Exports.tsx                    # Document export center + simulated podcast/video (402 lines)
            ├── Files.tsx                      # File search, preview, organize plan, operations (464 lines)
            ├── Library.tsx                    # Saved lessons & notes view (164 lines)
            ├── Overview.tsx                   # Concierge dashboard, live metrics, control bar (437 lines)
            ├── Security.tsx                   # Permissions, approvals, memory search/delete, E-stop (365 lines)
            ├── Settings.tsx                   # 10-section settings panel (571 lines)
            ├── System.tsx                     # Real-time CPU/RAM/disk/net/battery monitor (351 lines)
            ├── WebAutomation.tsx              # URL scraper + simulated browser workflow UI (279 lines)
            └── Welcome.tsx                    # 3-step onboarding wizard (211 lines)
```

---

## 3. Complete File & Module Inventory

### 3.1 Root & Configuration Files

| Path | Lines | Role | Key Dependencies / Configuration |
| :--- | ---: | :--- | :--- |
| `README.md` | 51 | Project overview (outdated prototype description) | Documents 15 routes, shortcuts, Tauri 2 wrapping instructions |
| `backend/requirements.txt` | 17 | Python dependencies | `fastapi>=0.115.0`, `uvicorn>=0.32.0`, `pydantic>=2.10.0`, `psutil>=6.0.0`, `httpx>=0.27.0`, `python-docx>=1.1.0`, `pillow>=11.0.0`, `beautifulsoup4>=4.12.0`, `pywin32>=308` (`win32`), `pytest>=8.0.0`; optional commented: `reportlab`, `mss`, `pyautogui`, `pytesseract`, `vosk`, `pyttsx3`. **Gap:** `requests` is imported by `local_ai.py`, `web_bridge.py`, `web_scrapping/*`, and `test_ai_doc_engines.py`, but omitted from `requirements.txt`. |
| `frontend/package.json` | 26 | NPM manifest | Runtime: `react@^18.3.1`, `react-dom@^18.3.1`, `lucide-react@^0.469.0`. Dev: `vite@^6.0.7`, `typescript@^5.7.2`, `tailwindcss@^3.4.17`. Scripts: `dev` (`vite --host 0.0.0.0 --port 3000 --strictPort`), `build` (`tsc -b && vite build`), `preview`. |
| `frontend/vite.config.ts` | 30 | Vite dev/build config | Serves on `0.0.0.0:3000`, proxies `/api` -> `http://localhost:8000` (with `ws: true`) and `/ws` -> `ws://127.0.0.1:8000`. |
| `frontend/tsconfig.json` | 20 | TypeScript config | `target: ES2020`, `strict: true`, `noEmit: true`, `jsx: react-jsx`, `noUnusedLocals: false`. |
| `frontend/tailwind.config.ts` | 62 | Tailwind theme tokens | Custom colors (`bg`, `surface`, `card`, `accent`, etc.), `Inter` + monospace fonts, `vora` easing. |
| `frontend/postcss.config.js` | 6 | PostCSS config | `tailwindcss`, `autoprefixer`. |
| `frontend/index.html` | 17 | SPA HTML entrypoint | Loads `/src/main.tsx`; **note:** includes external Google Fonts `<link>` tags (`fonts.googleapis.com`, `fonts.gstatic.com`), creating a minor external network call in online environments. |

### 3.2 Backend Core (`backend/app/`)

| Path | Lines | Role | Key Symbols & Dependencies |
| :--- | ---: | :--- | :--- |
| `backend/app/__init__.py` | 1 | Package marker | None |
| `backend/app/models.py` | 359 | Pydantic v2 domain & HTTP schemas | `PermissionLevel`, `TaskState`, `StepState`, `ActionPlan`, `ActionStep`, `ChatRequest`, `ChatResponse`, `TaskStatus`, `ApprovalRequest`, `MemoryCategory`, `MemoryItem`, `SystemStatus`, `Settings`, `SystemMetrics`, `ControlStatus`, `ActivityItem`, engine request schemas. Deps: `pydantic`, stdlib. |
| `backend/app/db.py` | 729 | SQLite persistence layer | `Database`, `DEFAULT_DB_PATH` (`backend/data/vora.db`). Manages 9 tables (see Section 5). **Bug:** `record_activity` & `list_activities` are defined twice (lines 336–371 vs 528–589), shadowing `activity_events` with `activity_log`. Deps: `sqlite3`, `threading`, `models`. |
| `backend/app/security.py` | 337 | Action allowlist, parameter validation, emergency stop | `SecurityManager`, `ActionSpec`, `SecurityError`, `EmergencyStopError`, `_PROTECTED_PREFIXES`. 18 allowlisted actions + 2 permanently blocked actions (`shell_exec`, `run_command`). Deps: `threading`, `pathlib`, `urllib.parse`, `models`. |
| `backend/app/nlu.py` | 519 | Deterministic-first 18-intent NLU + Ollama fallback | `HybridNLU`, `ALL_INTENTS`, `_make_step`. Splits compound queries (`;`, `and then`, `then`, `and`) into multi-step plans; regex-matches 18 intents; falls back to `ai_fallback_fn`. Deps: `re`, `models`, `security`. |
| `backend/app/orchestrator.py` | 210 | Step-by-step plan executor & approval state machine | `TaskOrchestrator` (`submit_plan`, `run_until_pause_or_done`, `approve_task`, `cancel_task`, `emergency_stop_all`). In-memory `_tasks` dict synced to `task_history` table. Deps: `threading`, `db`, `models`, `security`. |
| `backend/app/main.py` | 896 | FastAPI application factory & HTTP/WS controller | `create_app()`, `app = create_app()`, `_register_engine_handlers()`. Exposes 34 HTTP routes + 1 WebSocket (`/ws/system`). Dynamically imports `backend.engines.*` via `importlib.import_module`. Deps: `fastapi`, `psutil`, `asyncio`, `app.*`, `engines.*`. |

### 3.3 Backend Engines (`backend/engines/`)

| Path | Lines | Role | Key Symbols & Dependencies |
| :--- | ---: | :--- | :--- |
| `backend/engines/app_control.py` | 677 | Windows app discovery, Win32/UWP/shortcut launch, launch verification, close | `discover_installed_applications`, `resolve_application`, `open_application`, `close_application`, `list_running_apps`, `_verify_launch`, `KNOWN_APP_ALIASES`, `PROTECTED_SYSTEM_PROCESSES`. Deps: `psutil`, `subprocess`, `shutil`, `os`, optional `win32gui`/`win32process`/`winreg`, PowerShell `Get-StartApps`. |
| `backend/engines/desktop_vision.py` | 280 | On-demand screenshot, optional OCR, Win32 window enumeration | `capture_screenshot`, `active_window`, `list_windows`, `inspect_ui_elements`, `_run_local_ocr`. Deps: `psutil`, optional `mss`/`PIL.ImageGrab`, `pytesseract`+Tesseract binary, `cv2`+`numpy`, `win32gui`/`win32process`, `uiautomation`. |
| `backend/engines/doc_gen.py` | 431 | Local PDF/DOCX/TXT document generation | `generate_document`, `list_documents`, `_write_minimal_pdf` (pure-Python PDF 1.4 fallback). Modes: `fast`, `ai`, `research`. Deps: `python-docx`, optional `reportlab`, `backend.engines.local_ai`, `backend.engines.web_bridge`. |
| `backend/engines/file_manager.py` | 404 | Local file search, CRUD, extension-based organize plan | `search_files`, `open_file`, `create_directory`, `rename_file`, `move_file`, `copy_file`, `delete_file`, `build_organize_plan`, `execute_organize_plan`. Deps: `os`, `shutil`, `pathlib`, optional `send2trash`. |
| `backend/engines/input_control.py` | 327 | Windows mouse & keyboard automation via `ctypes.windll.user32` | `set_emergency_stop_checker`, `get_screen_bounds`, `move_mouse`, `click`, `double_click`, `right_click`, `scroll`, `drag`, `type_text`, `press_shortcut`, `select_all`, `copy`, `paste`. Deps: `ctypes`, `ctypes.wintypes`, `time`. |
| `backend/engines/local_ai.py` | 247 | Local Ollama HTTP REST client | `is_available`, `generate_text`, `generate_action_plan`, `unload_model`. Targets `http://127.0.0.1:11434`. Deps: `requests`, `json`, `re`. |
| `backend/engines/system_monitor.py` | 150 | On-demand Windows hardware & active-window metrics | `get_system_metrics`, `reset_caches`. Uses 5s TTL disk cache and monotonic network delta tracking. Deps: `psutil`, `threading`, `.desktop_vision`. |
| `backend/engines/voice_engine.py` | 381 | Offline push-to-talk STT & offline TTS | `get_voice_status`, `transcribe_audio`, `speak_text`. Supports Vosk / `whisper-cli` (STT), `win32com.client` SAPI / `pyttsx3` / `piper` (TTS), `sounddevice` / `pyaudio` mic listing. |
| `backend/engines/web_bridge.py` | 200 | Online connectivity check, default browser open, HTML scraper | `check_connectivity`, `open_url`, `scrape_url`, `get_saved_scrapes`. Deps: `requests`, `bs4`, `webbrowser`, `backend.web_scrapping.{internet_connection, scrapper, storage}`. |

### 3.4 Standalone Scripts, Stubs & Tests (`backend/`)

| Path | Lines | Role | Status / Notes |
| :--- | ---: | :--- | :--- |
| `backend/file_creation/choice.py` | 1 | Comment-only placeholder (`# this is a file creation directory...`) | **Dead/orphan stub**; replaced by `backend/engines/doc_gen.py`. |
| `backend/machine_learning/` | 0 files | Empty directory | **Empty placeholder**; local AI handled by `backend/engines/local_ai.py`. |
| `backend/web_scrapping/internet_connection.py` | 40 | Connectivity probe via Google `generate_204` & Cloudflare `trace` | Used by `web_bridge.py` and `scrape_web.py`. |
| `backend/web_scrapping/scrapper.py` | 124 | URL validation, auth-page guard, BeautifulSoup text extraction | `validate_url`, `_is_login_url`, `scrape_from_web` used by `web_bridge.py` & CLI. |
| `backend/web_scrapping/storage.py` | 88 | JSONL append/dedup storage in `scraped_data.json` | Used by `web_bridge.py` and `scrape_web.py`. |
| `backend/web_scrapping/scrape_web.py` | 40 | Interactive CLI web scraper (`input()` prompt) | Standalone script (`__main__`), not called by FastAPI. |
| `backend/web_scrapping/scraped_data.json` | 2 (15 KB) | Stored JSONL scrape archive | Active data store for `storage.py`. |
| `backend/web_scrapping/webscrapping.md` | 118 | Scraper docs (references `scraped_data.txt`, actual file is `.json`) | Slightly out of sync with `storage.py`. |
| `backend/tests/test_core.py` | 258 | Core DB, Security, NLU, Orchestrator, FastAPI tests | Imports `backend.app.*`. |
| `backend/tests/test_os_engines.py` | 181 | File manager, app control, vision, input control tests | Inserts `backend/` on `sys.path`; imports `engines.*`. |
| `backend/tests/test_ai_doc_engines.py` | 267 | `local_ai`, `web_bridge`, `doc_gen`, `voice_engine` tests | Imports `backend.engines.*` and `backend.web_scrapping.storage`. |
| `backend/tests/test_phase1_apps.py` | 237 | Phase 1 app discovery/launch/activity tests | Imports `backend.app.main` & `backend.engines.app_control`. |
| `backend/tests/test_phase2_system_monitor.py` | 87 | Phase 2 `system_monitor` schema & delta tests | Inserts `backend/` on `sys.path`; imports `engines.system_monitor`. |

### 3.5 Frontend Application (`frontend/src/`)

| Path | Lines | Role | Dependencies / Notes |
| :--- | ---: | :--- | :--- |
| `frontend/src/main.tsx` | 5 | Entrypoint | Renders `<App />` into `#root`; loads `./styles/globals.css`. |
| `frontend/src/App.tsx` | 167 | Root shell, `StrictMode`, `AppProvider`, lazy screen router, global shortcuts | Lazy-loads 13 screens; eager-loads `Welcome`. Maps `chat` & `learn` to `Chat`. |
| `frontend/src/styles/globals.css` | 265 | CSS variables, animations, `.perf-efficiency` zero-motion rules | Mirrors `tailwind.config.ts`. |
| `frontend/src/state/AppContext.tsx` | 609 | Global state provider | Holds `perfMode`, layout toggles, toasts, `backendStatus`, `tasks`, `backendSettings`, `controlMode`, `activeWindow`, `liveMetrics`, `metricsHistory`, `voiceStatus`, `activities`; manages `/ws/system` WebSocket. |
| `frontend/src/lib/types.ts` | 268 | UI domain TypeScript types | `PerfMode`, `ViewId`, `AssistantStatus`, `ChatMessage`, `Conversation`, `SystemSnapshot`, `AppInfo`, `AutomationRun`, etc. |
| `frontend/src/lib/mock.ts` | 127 | Cleared mock data (`[]` and zeroed `systemSnapshot`) | Preserves symbol exports for screens that still reference them. |
| `frontend/src/lib/router.tsx` | 24 | Hash router (`window.location.hash`) | `useRoute()`, `getHashRoute()`. Default route `'welcome'`. |
| `frontend/src/lib/focusSearch.ts` | 17 | `Ctrl+F` search focus event bus | `useFocusSearch()`, `fireFocusSearch()`. |
| `frontend/src/lib/api.ts` | 567 | Primary VORA API client + re-exports `./api/index` | Defines `voraHealthApi`, `voraChatApi`, `tasksApi`, `emergencyApi`, `memoryApi`, `settingsApi`, `filesApi`, `appsApi`, `activitiesApi`, `visionApi`, `voiceApi`, `docsApi`, `webApi`, `controlApi`, `systemApi`, `getSystemWsUrl`, `voraApi`. |
| `frontend/src/lib/api/index.ts` | 59 | Re-export barrel for legacy `./api/*` | Re-exported by `api.ts`. |
| `frontend/src/lib/api/config.ts` | 78 | Base URL (`/api`) & `backendMode` (`auto`\|`live`\|`mock`) persistence | Reads/writes `localStorage` keys `vora.apiBaseUrl` and `vora.backendMode`. |
| `frontend/src/lib/api/client.ts` | 300 | `request<T>()` JSON fetch wrapper + `sseStream<T>()` | Used by both `api.ts` (`request`) and `endpoints.ts` (`request`, `sseStream`). |
| `frontend/src/lib/api/endpoints.ts` | 242 | **Legacy OpenAI/RAG endpoint wrappers** (`/v1/chat/completions`, `/v1/models`, `/v1/rag/*`, etc.) | **Orphaned / mismatched**: only `api.chat.stream` is referenced by `Chat.tsx` as a fallback when `backendMode === 'mock'` or `voraChatApi` fails in `auto` mode. |
| `frontend/src/lib/api/mockFallback.ts` | 148 | Mock fallback wrapper for `endpoints.ts` | Exports `isFallbackableError` (used by `Chat.tsx`); other mock helpers are only used by `endpoints.ts`. |
| `frontend/src/lib/api/types.ts` | 206 | `ApiError` class + legacy OpenAI/RAG types | `ApiError` is used by `Chat.tsx` and `System.tsx`. |
| `frontend/src/components/ui.tsx` | 537 | Primitive UI components | `Button`, `IconButton`, `Badge`, `Card`, `Modal`, `Toggle`, `SearchInput`, `StatusPill`, `Toast` helpers, etc. |
| `frontend/src/components/charts.tsx` | 212 | Hand-rolled SVG charts | `Sparkline`, `MiniBars`, `Donut`, `DualSpark`. |
| `frontend/src/components/Markdown.tsx` | 329 | Custom markdown, code highlight, HTML math, `SignalFlowDiagram` | Zero external markdown dependencies. |
| `frontend/src/components/layout.tsx` | 487 | App chrome | `LogoMark`, `Sidebar`, `TopBar`, `NotificationsPanel`, `ToastHost`, `HaltedBanner`. |
| `frontend/src/components/overlays.tsx` | 344 | Global overlays | `CommandPalette` (`Ctrl+K`), `ShortcutsOverlay` (`?`), `SHORTCUTS`. |
| `frontend/src/screens/Welcome.tsx` | 211 | `#/welcome` onboarding (3 steps) | Local state only; does not persist onboarding choices to backend. |
| `frontend/src/screens/Chat.tsx` | 780 | `#/chat` & `#/learn` | Calls `voraChatApi.send`, `voiceApi`, `tasksApi` (via context), falls back to `api.chat.stream`; conversation sidebar uses empty `mock.ts` `conversations`. |
| `frontend/src/screens/Explain.tsx` | 254 | `#/explain` lecture mode | Uses empty `mock.ts` `lectureMeta`/`lectureSections` + 1s `setInterval` timer. |
| `frontend/src/screens/Library.tsx` | 164 | `#/library` saved lessons | Uses empty `mock.ts` `lessons`/`conversations`; no API calls. |
| `frontend/src/screens/Exports.tsx` | 402 | `#/exports` export center | Calls `docsApi.list` and `docsApi.generate` for PDF/TXT; mock interval for podcast/video in mock mode. |
| `frontend/src/screens/Overview.tsx` | 437 | `#/overview` dashboard | Consumes `AppContext` (`systemStatus`, `liveMetrics`, `tasks`, `pendingApprovals`, `controlMode`, `activeWindow`, `activities`). |
| `frontend/src/screens/System.tsx` | 351 | `#/system` hardware monitor | Consumes `AppContext.liveMetrics` AND runs its own `systemApi.metrics()` polling loop (`1s`/`5s`). |
| `frontend/src/screens/Files.tsx` | 464 | `#/files` file manager | Calls `filesApi.{search,open,createDir,rename,move,copy,remove,organize}`. **Contract mismatches on `search` and `remove`.** |
| `frontend/src/screens/Apps.tsx` | 431 | `#/apps` application launcher | Calls `appsApi.{installed,running,launch,close}`; workspace profiles & groups from empty `mock.ts`. |
| `frontend/src/screens/Automations.tsx` | 326 | `#/automations` task/workflow center | Displays live `AppContext.tasks` + empty `mock.ts` `workflows`/`automationRuns`. |
| `frontend/src/screens/WebAutomation.tsx` | 279 | `#/web-automation` web scraper UI | Calls `webApi.status` and `webApi.scrape`; browser step playback is UI-only state. |
| `frontend/src/screens/Security.tsx` | 365 | `#/security` approvals, E-stop, memory inspector | Calls `memoryApi.{search,remove}`, `approveTask`, E-stop; `permissionRows` & `securityEvents` from empty `mock.ts`. |
| `frontend/src/screens/Activity.tsx` | 225 | `#/activity` activity & task timeline | Calls `activitiesApi.list` + `memoryApi.search('', 'task_history')` + `AppContext.tasks`. |
| `frontend/src/screens/Settings.tsx` | 571 | `#/settings` 10-section settings | Persists `performance_mode`, `voice_*`, `offline_only` via `updateBackendSettings`; `launchAtLogin`, `tray`, `lang`, `fontSize`, `models`, `telemetry`, `permissions` are local UI state only. |

---

## 4. Entry Points & Runtime Stack

### Observed Entry Points
1. **Backend ASGI App (`backend/app/main.py`)**: Instantiates `app = create_app()` at module import time (line 896). Contains no `if __name__ == "__main__":` launcher; must be started externally (e.g., `uvicorn backend.app.main:app --host 127.0.0.1 --port 8000`).
2. **Frontend SPA (`frontend/src/main.tsx` -> `frontend/src/App.tsx`)**: Mounted via Vite dev server (`npm run dev` on `http://0.0.0.0:3000`, proxying `/api` and `/ws` to `127.0.0.1:8000`) or static build (`frontend/dist/`).
3. **Standalone CLI Scraper (`backend/web_scrapping/scrape_web.py`)**: Interactive CLI `main()` (`if __name__ == "__main__":`), independent of FastAPI.

### Observed vs. Documented Stack Summary

| Layer | `README.md` / UI Claims | Observed in Repository | Verification Status |
| :--- | :--- | :--- | :--- |
| Desktop Shell | Tauri 2 + Rust (`README.md:46`, `Settings.tsx:522`) | **Absent** — no `src-tauri/`, `Cargo.toml`, or Electron files | Verified by file tree inspection |
| Frontend | React 18 + TS + Tailwind 3 + Vite + `mock.ts` only | React 18.3.1 + TS 5.7.2 + Tailwind 3.4.17 + Vite 6.0.7 + live `api.ts` + zeroed `mock.ts` | Verified by `package.json` & source inspection |
| Backend API | "No backend" (`README.md:6`) | FastAPI `>=0.115.0` + Pydantic `>=2.10.0` + Uvicorn `>=0.32.0` (`backend/app/main.py`) | Verified by `requirements.txt` & `main.py` |
| Persistence | None / browser only | SQLite (`backend/data/vora.db`) + JSONL (`backend/web_scrapping/scraped_data.json`) + `localStorage` | Verified by `db.py` & `vora.db` |
| Local AI & Voice | None / simulated | Optional Ollama HTTP client (`local_ai.py`) + optional Vosk/whisper.cpp/SAPI/pyttsx3/Piper (`voice_engine.py`) | Static code inspection (`NOT VERIFIED` live) |

---

## 5. Database Schema Snapshot (`backend/data/vora.db`)

Verified via read-only `sqlite3` inspection (`file:.../vora.db?mode=ro`):

| Table | Observed Rows | Primary Role & Owner |
| :--- | ---: | :--- |
| `activity_events` | **0** | **Dead/shadowed table** — `Database.record_activity` & `list_activities` (lines 336–371) are overwritten by duplicate definitions at lines 528–589. |
| `activity_log` | 37 | Active event log written by `main.py` (chat, app launch/search/fail, control, security). |
| `app_registry` | 137 | Cached discovered Windows apps (`name`, `executable`, `application_type`, `aliases_json`), synced on `GET /api/applications`. |
| `conversations` | 18 | Persisted chat threads (`id`, `title`, `topic`, `pinned`, `saved`). |
| `messages` | 36 | Chat messages (`conversation_id` FK with `ON DELETE CASCADE`, `role`, `content`, `intent`). |
| `task_history` | 14 | Task execution snapshots (`id`, `title`, `intent`, `status`, `progress`, `steps_json`, `error`). |
| `generated_documents` | 0 | Metadata of documents created via `doc_gen.py`. |
| `preferences` | 0 | Key-value JSON settings (`vora_settings`). |
| `website_registry` | 0 | Browsed/scraped URLs upserted by `_handle_browse_web` / `_handle_scrape_web`. |
