# VORA Backend Functional Audit (`audit/BACKEND_AUDIT.md`)

**Auditor:** Agent 2 — Backend Functional Auditor  
**Scope:** All Python modules under `backend/` (`backend/app/*`, `backend/engines/*`, `backend/web_scrapping/*`, `backend/file_creation/*`, `backend/machine_learning/`, `backend/tests/*`, `backend/requirements.txt`) and read-only inspection of `backend/data/vora.db` and the pre-existing running backend process (`127.0.0.1:8000`, PID `5876`).  
**Mode:** Strictly read-only inspection (zero source/test modifications, no package installations, no destructive/app-launch tests).

---

## 1. Executive Summary

The VORA backend has a solid architectural skeleton (`FastAPI` + `HybridNLU` + `SecurityManager` + `TaskOrchestrator` + SQLite `Database` + modular Windows `engines/`), and several engines (`app_control`, `system_monitor`, `file_manager`, `doc_gen`, `desktop_vision`, `web_bridge`) contain genuine, non-stubbed implementations.

However, static code inspection and read-only live checks uncovered **3 Critical**, **7 High**, **8 Medium**, and **4 Low** defects/gaps where cross-module contracts, security confirmation gates, persistence, or runtime wiring are broken:

1. **CRITICAL — Direct Destructive File Endpoints (`/api/files/rename`, `/api/files/move`, `/api/files/delete`) Always Fail with HTTP 403:** `_run_guarded` (`backend/app/main.py:623-630`) passes `"_confirmed"` into `SecurityManager.validate_action()` (`backend/app/security.py:310-313`) before stripping it, which unconditionally rejects `"_confirmed"` as an unknown parameter even when `confirm=True`.
2. **CRITICAL — Local AI NLU Fallback Schema Mismatch (`nlu.py` vs `local_ai.py`):** `local_ai.generate_action_plan()` (`backend/engines/local_ai.py:150, 202`) outputs steps keyed by `"action"`, whereas `HybridNLU.parse()` (`backend/app/nlu.py:88`) reads `raw_step.get("action_id", "")`, causing `SecurityManager.get_spec("")` to raise and get swallowed on every step (`nlu.py:93`). Local AI NLU planning never produces executable steps.
3. **CRITICAL — Duplicate Method Definitions in `Database` (`backend/app/db.py`) Orphan `activity_events` Table:** `Database` defines `record_activity` and `list_activities` twice (`db.py:336-371` targeting `activity_events`, then `db.py:528-589` targeting `activity_log`). Python silently overwrites the first definitions. Live `backend/data/vora.db` confirms `activity_events` has `0` rows while `activity_log` has `37` rows.
4. **HIGH — Confirmation Bypass, Disconnected Control Mode, Missing Physical Input Interruption, Lock Contention, & Stale Live Process:**
   - Direct endpoints `/api/apps/close`, `/api/vision/input`, and `/api/files/organize` (`execute=True`) bypass `CONFIRM` approval (`main.py:673, 741, 835`).
   - `/api/control/{start,pause,stop}` mutates `app.state.control_mode` (`main.py:783-811`), which is never checked by `TaskOrchestrator`, `SecurityManager`, or `input_control`.
   - `input_control.py` has zero physical mouse/keyboard interruption detection (only a software emergency-stop callback) and ignores `SendInput`/`SetCursorPos` return values (silent failure on UAC/elevated windows).
   - `TaskOrchestrator.run_until_pause_or_done()` (`orchestrator.py:79-162`) holds `self._lock` across blocking I/O/sleeps, blocking `/api/health`, `/api/control/status`, and `/api/emergency-stop` HTTP responses.
   - Read-only check against the pre-existing `uvicorn` server on `127.0.0.1:8000` (PID `5876`, uptime `1051.5s`) returned `404 Not Found` on `GET /api/system/metrics` (not registered in its `/openapi.json`), confirming the running process predates Phase 2 edits in `backend/app/main.py`.

---

## 2. Environment & Dependency Inventory (Read-Only Observed)

Python environment inspection (`importlib.util.find_spec`) vs `backend/requirements.txt`:

| Package | In `requirements.txt`? | Installed? | Backend Usage & Impact |
| :--- | :--- | :--- | :--- |
| `fastapi`, `uvicorn`, `pydantic`, `psutil`, `python-docx`, `pillow`, `beautifulsoup4`, `pywin32`, `pytest` | Yes | Yes | Core framework, DOCX, ImageGrab, HTML parsing, Win32 APIs |
| `httpx` | Yes (`>=0.27.0`) | Yes | **Unused** anywhere in `backend/` |
| `requests` | **No (Missing)** | Yes | Required by `local_ai.py`, `web_bridge.py`, `scrapper.py`, `internet_connection.py` |
| `send2trash` | **No (Missing)** | Yes | Optional in `file_manager.delete_file()` (silently falls back to permanent `unlink`/`rmtree` if absent) |
| `reportlab` | Commented optional | **No** | `doc_gen.py` falls back to pure-Python PDF 1.4 writer (`_write_minimal_pdf`) |
| `mss` | Commented optional | **No** | `desktop_vision.py` falls back to `PIL.ImageGrab` |
| `pytesseract`, `cv2`, `uiautomation` | Optional / unlisted | **No** | Local OCR unavailable; `inspect_ui_elements` falls back to `win32gui.EnumChildWindows` |
| `vosk`, `sounddevice`, `pyaudio`, `pyttsx3` | Commented / unlisted | **No** | STT unavailable (`stt_backend="none"`, `mics=[]`); TTS uses `win32com.client` (`windows_sapi`) |

---

## 3. Module-by-Module Backend Audit

### 3.1 `backend/app/main.py` (FastAPI Entrypoint, Wiring, Endpoints & WebSocket)

**Observed Live Runtime Check (`127.0.0.1:8000`, PID `5876`, read-only GETs):**
- `GET /api/health` -> `200` (`cpu_percent: 0.0`, `ram_percent: 56.4`, `ollama_available: false`, `voice_available: true`, `uptime_seconds: 1051.5`).
- `GET /api/security/actions`, `/api/settings`, `/api/control/status`, `/api/system/active-window`, `/api/voice/status`, `/api/docs/list`, `/api/memory`, `/api/activities?limit=5`, `/api/tasks` -> `200`.
- `GET /api/system/metrics` -> **`404 Not Found`** on the currently running PID `5876` process (`GET /openapi.json` confirms `/api/system/metrics` is absent in that older running process, even though `/api/system/metrics` and `/ws/system` exist in `backend/app/main.py:757-781`).

**Endpoint & Wiring Audit (`backend/app/main.py`):**

| Endpoint / Handler | Line(s) | Wired To | Real Execution vs Issue |
| :--- | :--- | :--- | :--- |
| CORS Middleware | `321-335` | `localhost:{3000,5173}`, `tauri://localhost`, `{http,https}://tauri.localhost` | Properly configured for dev & Tauri. |
| App Lifespan / Shutdown | Missing | `db.close()` never registered | SQLite connection is never closed cleanly on shutdown; no `psutil.cpu_percent(interval=None)` startup priming (explains `cpu_percent: 0.0` on live `/api/health`). |
| `GET /api/health` | `385-429` | `psutil`, `orchestrator`, `local_ai`, `voice_engine` | Synchronous HTTP probe to Ollama (`2s` timeout) and mic enumeration on every health poll; `cpu_percent(interval=None)` returns `0.0` on initial/rapid calls. |
| `POST /api/chat` | `435-509` | `db`, `nlu`, `orchestrator`, `local_ai` | Real NLU + orchestrator execution. **Issues:** (1) Marks `unconfirmed` app launches (`verified=False`) and `{"ok": False}` engine returns (e.g. `close_app` failure) as `"Completed: ..."`; (2) When `plan.steps` is empty and `use_ai_fallback=True`, calls `local_ai` twice (`nlu.parse` -> `generate_action_plan`, then `chat` -> `is_available` + `generate_text`). |
| `GET /api/tasks`, `GET /api/tasks/{task_id}` | `515-524` | `orchestrator` | Reads only in-memory `orchestrator._tasks`; tasks persisted in SQLite `task_history` across restarts are never reloaded. |
| `POST /api/tasks/{task_id}/approve`, `/cancel` | `526-556` | `orchestrator`, `db` | Functional for in-memory tasks awaiting approval or active. |
| `POST /api/emergency-stop` | `558-584` | `security`, `orchestrator`, `db` | Supports `?reset=true` and JSON `{"reset": true}`. Sets `app.state.control_mode` to `"PAUSED"` or `"USER_CONTROL"`. |
| `GET /api/security/actions` | `586-591` | `security` | Real allowlist listing. |
| `GET /api/memory`, `DELETE /api/memory/{cat}/{id}` | `597-607` | `db` | Real SQLite search/delete across 7 categories. |
| `GET /api/settings`, `PUT /api/settings` | `609-615` | `db` | Persists to SQLite `preferences` (`vora_settings`). |
| `_run_guarded()` | `621-638` | `security` | **CRITICAL:** Validates `params` BEFORE stripping `_confirmed`, breaking `rename`, `move`, `delete`. |
| `POST /api/files/search`, `/open`, `/create-dir`, `/copy` | `641-664` | `file_manager` via `_run_guarded` | Real execution. |
| `POST /api/files/rename`, `/move`, `DELETE /api/files/delete` | `654-668` | `file_manager` via `_run_guarded` | **BROKEN (HTTP 403):** Always fails `SecurityManager.validate_action()` due to disallowed key `"_confirmed"`. |
| `POST /api/files/organize` | `670-674` | `file_manager` | When `execute=True`, bypasses `require_confirm=True` even though `organize_files` is `PermissionLevel.CONFIRM`. When `execute=False`, bypasses `SecurityManager` completely (no path validation, no emergency stop check, uncaught exceptions -> 500). |
| `GET /api/applications` | `677-690` | `app_control`, `db.sync_discovered_apps` | Real Windows discovery + DB sync. |
| `POST /api/applications/launch` | `692-694` | `_handle_open_app` | Real execution + detailed `APPLICATION_*` activity logging. |
| `GET /api/activities` | `696-702` | `db.list_activities` | Reads `activity_log` (not `activity_events`). |
| `GET /api/apps/running`, `/api/apps/installed` | `704-731` | `app_control` | Duplicate discovery route (`/api/apps/installed` skips `db.sync_discovered_apps`, adds `q` filter). |
| `POST /api/apps/open` | `733-737` | `_handle_open_app`, `db` | **Bug:** Duplicates activity logging and writes `"Launched ..."` with `status="ok"` even if `res["verified"]` is `False`. |
| `POST /api/apps/close` | `739-743` | `app_control.close_application` | **Bugs:** Bypasses `require_confirm=True` (`close_app` is `CONFIRM`); logs `"Closed ..."` `status="ok"` even when `close_application` returns `{"ok": False}`. |
| `GET /api/system/active-window` | `749-755` | `desktop_vision.active_window` | Real foreground window lookup. |
| `GET /api/system/metrics` | `757-763` | `system_monitor.get_system_metrics` | Real metrics in source (`main.py:757`); **404 on live PID `5876`** (stale process). |
| `WS /ws/system` | `765-781` | `system_monitor.get_system_metrics` | Async WebSocket using `asyncio.to_thread`; silently swallows non-disconnect exceptions (`lines 777-781`). |
| `GET/POST /api/control/{status,start,pause,stop}` | `783-811` | `app.state.control_mode` | **Disconnected:** `control_mode` is never enforced by `orchestrator`, `security`, or `input_control`. |
| `POST /api/vision/screenshot`, `GET /api/vision/windows` | `814-824` | `desktop_vision` | Real screenshot & window enumeration. |
| `POST /api/vision/input` | `826-835` | `input_control` via `_run_guarded` | **Bug:** Bypasses `require_confirm=True` for `CONFIRM` actions (`keyboard_op`, `mouse_op`); omits `button` parameter. |
| `GET /api/voice/status`, `POST /api/voice/transcribe`, `/speak` | `838-862` | `voice_engine` | `transcribe`/`speak` return `{"ok": False}` instead of raising `RuntimeError`, so `except RuntimeError` never triggers (HTTP 200 on failure). Ignores `settings.voice_enabled` and `settings.voice_mic`. |
| `GET /api/docs/list`, `POST /api/docs/generate` | `865-875` | `doc_gen`, `db` | `docs_list` returns inconsistent schema (`fs_docs` vs `db_docs`). `_handle_create_doc` (`189-208`) ignores `settings.local_ai_model`, `num_ctx`, `local_ai_url`, `local_ai_enabled`, `offline_only`. |
| `GET /api/web/status`, `POST /api/web/open`, `/scrape` | `878-891` | `web_bridge` | Never checks `settings.offline_only`. `/api/web/scrape` returns HTTP 200 with `{"ok": False}` on failure. |

---

### 3.2 `backend/app/db.py` (SQLite Persistence)

- **Schema & Live DB Verification:** `backend/data/vora.db` contains 9 tables: `conversations` (18 rows), `messages` (36), `website_registry` (0), `app_registry` (137), `preferences` (0), `generated_documents` (0), `task_history` (14), `activity_events` (0), `activity_log` (37).
- **Duplicate Method Override (`db.py:336-371` vs `528-589`):** `Database.record_activity` and `Database.list_activities` are defined twice. The second pair overwrites the first, leaving `activity_events` completely unused.
- **Locking & Concurrency (`db.py:29-34`):** Single `sqlite3.connect(..., check_same_thread=False)` protected by `threading.RLock()`. No `PRAGMA journal_mode=WAL` or `busy_timeout` is configured.
- **Memory Search Limitations (`db.py:595-712`):** `search_memory()` pulls rows into Python (`LIMIT 200` on `messages` and `task_history` *before* filtering, no limit on other 5 tables) and filters in Python, so older matching messages/tasks past the newest 200 are unreachable.
- **App Registry Duplicate Risk (`db.py:277-330`):** `sync_discovered_apps()` uses deterministic UUIDv5 IDs (`f'{app_type}:{display_name.lower()}'`), whereas `upsert_app()` uses random UUIDv4 IDs (`app-{hex}`), allowing duplicate entries for the same app. Stale apps are never pruned on sync.
- **Unchecked JSON Parsing (`db.py:414, 585, 661`):** `json.loads` on stored columns has no `JSONDecodeError` guard.

---

### 3.3 `backend/app/nlu.py` & `backend/app/models.py`

- **Broken `local_ai` Fallback Contract (`nlu.py:88` vs `local_ai.py:150, 202`):** `local_ai.generate_action_plan()` emits `{"action": ..., "params": ..., "description": ...}`, while `HybridNLU.parse()` reads `raw_step.get("action_id", "")` and silently `continue`s on `SecurityError`. All AI-planned steps are discarded.
- **`ALL_INTENTS` Drift (`nlu.py:12-31`):** Includes `"multi_step"` (not a `SecurityManager` action) and omits `"organize_files"` (which is in `_classify_single` and `SecurityManager`).
- **Regex / Entity Extraction Edge Cases (`nlu.py:117-519`):**
  - `"open notepad.exe"` or `"open google.com"` matches the extension regex (`\.[a-zA-Z0-9]{1,6}$`) at line `485` and is misrouted to `open_file` (failing with `FileNotFoundError` against CWD) instead of `open_app` or `browse_web`.
  - `create_doc` mode detection (`nlu.py:337`) checks substring `"ai" in low` and `"research" in low`, so queries like `"create pdf report on Taiwan"` or `"email summary"` falsely trigger `"ai"` mode.
  - `_try_multi_step` (`nlu.py:121`) splits on `" and "`; `"open Word and Excel"` fails multi-step parsing (`"Excel"` is not a command) and falls back to `open_app("Word and Excel")`.
  - `search_files` defaults `directory` to `"."` (backend process working directory) when no folder is specified (`nlu.py:293`).
  - `mouse_op` (`nlu.py:447-456` + `main.py:276`): `"move mouse"` without coordinates produces `{action: "move"}`, which `_handle_mouse_op` defaults to `(0, 0)` (top-left corner).

---

### 3.4 `backend/app/orchestrator.py` & `backend/app/security.py`

- **`TaskOrchestrator` (`orchestrator.py`):**
  - **Lock Contention (`orchestrator.py:79-162`):** `run_until_pause_or_done()` holds `self._lock` while executing blocking engine steps (`subprocess`, `time.sleep`, `requests`), blocking `list_tasks()`, `get_task()`, `approve_task()`, `cancel_task()`, and delaying `emergency_stop_all()`'s return (even though `trigger_emergency_stop()` sets the boolean flag before acquiring `self._lock`).
  - **Unbounded In-Memory State (`orchestrator.py:30`):** `_tasks` grows indefinitely with no eviction, and never reloads `task_history` from SQLite on startup.
  - **False Completion on `{"ok": False}` Returns (`orchestrator.py:133-136`):** Engines returning `{"ok": False, "error": ...}` without raising (`close_application`, `scrape_url`, `doc_gen` research error) are marked `StepState.DONE` / `TaskState.COMPLETED`.
- **`SecurityManager` (`security.py`):**
  - **Validator Gaps:** `screenshot` (`save_path` param, `security.py:217`) and `create_doc` (`settings.output_dir`) lack `_validate_file_write`; `_PROTECTED_PREFIXES` (`34-43`) does not block drive roots like `C:\` on `delete_file`; `_validate_url` (`68-74`) permits SSRF to `127.0.0.1` / private IPs; `_SHELL_INJECTION_RE` (`45`) omits `^`, `\r`, `\n` (unlike `app_control.py:16`).
  - **Unused Settings:** `settings.confirm_destructive` and `settings.offline_only` are never enforced by `SecurityManager`.

---

### 3.5 `backend/engines/*`

1. **`app_control.py`:**
   - **Real Implementation:** Discovers Win32 (`KNOWN_APP_ALIASES` + `shutil.which` + `KNOWN_WINDOWS_PATHS`), Registry `App Paths` (`winreg`), Start Menu `.lnk` shortcuts, and UWP/Store apps (`powershell Get-StartApps`). Launches via `explorer.exe shell:AppsFolder\<id>` (UWP), `os.startfile`, or `subprocess.Popen(..., shell=False)`. Verifies via new windows / new PIDs / already-running process names.
   - **Bugs:**
     - `_DISCOVERY_CACHE` (`294-295`) does not include `include_uwp` in its cache key, returning stale UWP/non-UWP results for 60s when toggled.
     - `discover_installed_applications` (`300-314`) deduplicates solely by `display_name.lower()`, dropping alternate launch types when a shortcut shares a UWP name.
     - `_verify_launch` (`498`) accepts *any* new PID with a new visible window (`pid not in baseline_pids`) regardless of title/process, risking false verification from unrelated background popups. Conversely, `calc.exe` spawns `CalculatorApp.exe` (not in `expected_names`), failing `already_running` fallback (`536`).
     - `close_application` (`614-677`) does not resolve UWP/DB aliases (`CalculatorApp.exe`, `WindowsCamera.exe`) and returns `{"ok": False}` instead of raising on `taskkill` failure.
     - `resolve_application` (`381`) accepts any `extra_aliases` entry containing `"!"` as a UWP target without character validation.
2. **`system_monitor.py`:**
   - **Real Implementation:** On-demand `psutil` metrics (CPU, RAM, 5s TTL disk cache, network delta KB/s, battery) + `desktop_vision.active_window()`. Spawns zero idle threads.
   - **Issues:** Shared global `_net_prev` (`17, 48-74`) causes noisy/short delta windows when multiple callers (REST + WS) poll concurrently; `psutil.cpu_percent(interval=None)` returns `0.0` on first call; `os.getcwd()` drive used for disk (`37`); exceptions in `active_window()` silently swallowed (`126-127`).
3. **`input_control.py`:**
   - **Real Implementation:** Direct Win32 `ctypes.windll.user32` (`SetCursorPos`, `mouse_event`, `SendInput`, `keybd_event`, `GetSystemMetrics`) with virtual screen bounds validation and emergency-stop callback.
   - **Issues:**
     - **No physical input interruption:** Does not monitor physical mouse movement/clicks/keys to auto-pause or yield control to the user.
     - **Silent UIPI / OS failures:** Return values of `SendInput()` and `SetCursorPos()` are never checked; targeting an elevated window silently fails while returning `{"ok": True}`.
     - Extended keys (`left`, `up`, `win`, `del`, etc.) lack `KEYEVENTF_EXTENDEDKEY` in `press_shortcut()`; `_validate_coordinates` accepts `bool` (`isinstance(True, int)` is `True`); module-global `_emergency_stop_checker`.
4. **`desktop_vision.py`:**
   - **Real Implementation:** `capture_screenshot` (`mss` -> `PIL.ImageGrab` fallback, optional Tesseract/OpenCV OCR), `list_windows`, `active_window`, `inspect_ui_elements` (`uiautomation` -> `EnumChildWindows`).
   - **Issues:** `inspect_ui_elements()` (`206-280`) is **orphaned** (not wired to `main.py` or `security.py`); `VisionScreenshotRequest` omits `region` and `include_base64`; if `mss` is present but `grab()` fails, it does not fall back to `ImageGrab`.
5. **`file_manager.py`:**
   - **Real Implementation:** Full local CRUD, search, and approval-gated `build_organize_plan` / `execute_organize_plan`.
   - **Issues:** `get_metadata()` (`104-109`) is **orphaned** from `main.py`/`security.py`; `delete_file()` silently falls back to permanent `shutil.rmtree`/`unlink` if `send2trash` is absent (`send2trash` is missing from `requirements.txt`).
6. **`doc_gen.py`:**
   - **Real Implementation:** Generates real `.txt`, `.docx` (`python-docx`), and `.pdf` (ReportLab or pure-Python PDF 1.4 writer) in `fast`, `ai`, and `research` modes.
   - **Issues:** `_write_minimal_pdf` replaces non-Latin-1 characters with `?`; `_write_pdf` (ReportLab path, `316-318`) fails to XML-escape `title` and `heading`; `_handle_create_doc` (`main.py:191`) omits `model`, `num_ctx`, and `local_ai_enabled`/`offline_only` settings; `research` mode returns `{"ok": False}` on scrape error.
7. **`local_ai.py`:**
   - **Real Implementation:** Real Ollama HTTP client (`is_available`, `generate_text`, `generate_action_plan`, `unload_model`).
   - **Issues:** `"action"` vs `"action_id"` schema mismatch with `nlu.py`; `unload_model()` (`228-247`) is **orphaned**; imports `requests` (missing from `requirements.txt`).
8. **`voice_engine.py`:**
   - **Real Implementation:** Optional offline STT (`vosk` / `whisper.cpp`) and TTS (`win32com.client` Windows SAPI / `pyttsx3` / `piper`).
   - **Issues:** Piper TTS (`357-377`) generates and immediately deletes the `.wav` without playing audio; `get_voice_status()` ignores `settings.voice_model`; `/api/health` reports `voice_available: true` when only SAPI TTS is available and STT/mics are absent; `transcribe_audio` ignores `settings.voice_mic`; voice is not connected to `/api/chat`.
9. **`web_bridge.py`, `backend/web_scrapping/*`, `backend/file_creation/choice.py`, `backend/machine_learning/`:**
   - `web_bridge._fetch_clean_html` (`38-132`) duplicates `scrapper.scrape_from_web` (`scrapper.py:47-124`), and `scrapper.scrape_from_web` is unused by the FastAPI backend.
   - `storage.STORAGE_FILE` (`scraped_data.json`) uses JSON Lines format (line 1 currently contains legacy Python `repr` string data), and `store_scraped_data` silently skips updating previously scraped URLs.
   - `settings.offline_only` is completely ignored by `web_bridge` and `/api/web/*`.
   - `backend/file_creation/choice.py` is a 2-line stub comment (orphaned); `backend/machine_learning/` is empty.

---

### 3.6 `backend/tests/*` Quality & Validity Audit

*(Static audit only; test execution is assigned to Agent 6.)*

| Test File | Genuine Coverage | Mocked / Masked / Missing Coverage |
| :--- | :--- | :--- |
| `test_core.py` | Real SQLite `:memory:` CRUD/search/delete, `SecurityManager` rules, all 18 deterministic NLU intents, `TaskOrchestrator` approval/cancel/emergency-stop, `/api/system/metrics` & `/ws/system`. | `test_fastapi_endpoints` sets `register_default_handlers=False` with lambda stubs; **never tests** `/api/files/{rename,move,delete,organize,search,open,create-dir,copy}`, `/api/apps/{open,close,running}`, `/api/vision/*`, `/api/voice/*`, `/api/docs/*`, `/api/web/*`. `test_nlu_ai_fallback_and_graceful_chat` mocks `"action_id"`, masking the real `"action"` mismatch with `local_ai.py`. |
| `test_os_engines.py` | Real `file_manager` CRUD/organize on `tmp_path`; real `list_running_apps`; real 64x64 `capture_screenshot`, `list_windows`, `active_window`, `inspect_ui_elements`. | `app_control.open_application` and `close_application` mock `shutil.which`, `os.startfile`, `psutil.process_iter`, `subprocess.run`. `input_control` mocks `_user32` completely (`MagicMock`), never exercising real `user32.dll` struct sizes or return values. |
| `test_ai_doc_engines.py` | Real `doc_gen` fast mode `.txt`/`.docx`/`.pdf` output verification; real `voice_engine.get_voice_status()`. | `local_ai`, `web_bridge`, `doc_gen` AI/research modes, and `voice_engine.speak_text` are 100% monkeypatched/mocked. Real WAV STT transcription is untested. |
| `test_phase1_apps.py` | Real `discover_installed_applications()` against Windows. | Launch, UWP resolution, crash detection, unavailable-app handling, and `/api/applications/launch` / `/api/chat` app tests mock `open_application`, `discover_installed_applications`, `Popen`, and `process_iter`. |
| `test_phase2_system_monitor.py` | Real `system_monitor.get_system_metrics()` schema & bounds against live OS. | Deterministic mocks used appropriately for TTL caching, network delta math, and missing battery/active window fallback. |

---

## 4. Classified Findings Register

### Critical

- **[BE-C01] Direct File Mutation Endpoints (`/api/files/rename`, `/api/files/move`, `/api/files/delete`) Always Return HTTP 403**
  - **Location:** `backend/app/main.py:621-630, 654-668` (`_run_guarded`, `files_rename`, `files_move`, `files_delete`) and `backend/app/security.py:310-313` (`SecurityManager.validate_action`).
  - **Evidence:** `files_rename`, `files_move`, and `files_delete` pass `"_confirmed": req.confirm` (or `confirm`) into `_run_guarded()`. `_run_guarded()` calls `security.validate_action(action_id, params)` at `main.py:623` *before* stripping `"_confirmed"` at `main.py:629`. `validate_action` rejects `"_confirmed"` because it is not in `ActionSpec.required_params` or `optional_params`.
  - **User Impact:** All direct REST calls to rename, move, or delete files fail unconditionally with `403 Action '...' received disallowed parameters: ['_confirmed']`, even when `confirm=True`.
  - **Recommendation:** Strip `"_confirmed"` (or handle confirmation check via a dedicated parameter) before calling `security.validate_action()`, and add FastAPI endpoint tests for `/api/files/{rename,move,delete}`.
  - **Dependencies:** None.

- **[BE-C02] Local AI NLU Fallback Completely Broken by `"action"` vs `"action_id"` Key Mismatch**
  - **Location:** `backend/app/nlu.py:88-94` (`HybridNLU.parse`) and `backend/engines/local_ai.py:150, 200-208` (`generate_action_plan`).
  - **Evidence:** `local_ai.generate_action_plan` prompts Ollama and returns step dicts containing `"action"`. `HybridNLU.parse` reads `raw_step.get("action_id", "")`, passing `""` to `_make_step()`, which raises `SecurityError` and is silently ignored by `except Exception: continue`.
  - **User Impact:** Ambiguous/natural-language commands that rely on local Ollama AI fallback never produce any executable action steps and silently fall back to conversational `"chat"`.
  - **Recommendation:** Align the schema (`"action_id"` in `local_ai.generate_action_plan` or accept `raw_step.get("action_id") or raw_step.get("action")` in `HybridNLU.parse`), update `ALL_INTENTS` (`nlu.py:12-31`) to match `SecurityManager`, and add an integration test without mismatched mocks.
  - **Dependencies:** None.

- **[BE-C03] Duplicate `record_activity` / `list_activities` Methods in `Database` Orphan `activity_events` Table**
  - **Location:** `backend/app/db.py:88-97, 336-371` vs `db.py:127-135, 528-589`.
  - **Evidence:** `Database` defines `record_activity` and `list_activities` twice. The second definitions (writing/reading `activity_log`) overwrite the first (writing/reading `activity_events`). Live inspection of `backend/data/vora.db` shows `activity_events: 0` rows vs `activity_log: 37` rows. Calls in `main.py:75-149` pass `application=...` and `error=...` expecting the first signature, which silently land inside `activity_log.metadata_json`.
  - **User Impact:** Schema and API contract drift (`task_id` parameter is dropped into `metadata`, `activity_events` table is dead weight), complicating activity queries and migrations.
  - **Recommendation:** Consolidate into a single canonical activity table and single `record_activity`/`list_activities` implementation preserving `application`, `task_id`, `error`, and `metadata`.
  - **Dependencies:** Coordinate with Frontend Activity panel schema (Agent 3).

### High

- **[BE-H01] Confirmation Bypass on Direct `CONFIRM`-Tier Endpoints**
  - **Location:** `backend/app/main.py:670-674` (`files_organize`), `739-743` (`apps_close`), `826-835` (`vision_input`).
  - **Evidence:** `close_app`, `keyboard_op`, `mouse_op`, and `organize_files` are `PermissionLevel.CONFIRM` (`security.py:126, 183, 227, 235`), yet those endpoints call `_run_guarded` without `require_confirm=True` (and `files_organize` with `execute=False` bypasses `SecurityManager` altogether).
  - **User Impact:** Direct HTTP calls can terminate apps, inject keyboard/mouse input, or reorganize folders without user confirmation.
  - **Recommendation:** Enforce `require_confirm=True` (or route through `TaskOrchestrator` approval flow) for all `PermissionLevel.CONFIRM` actions and validate `organize` preview paths via `SecurityManager`.
  - **Dependencies:** `[BE-C01]` (fix `_confirmed` stripping first).

- **[BE-H02] `control_mode` (`USER_CONTROL`/`ASSISTANT_CONTROL`/`PAUSED`) Not Enforced Anywhere**
  - **Location:** `backend/app/main.py:365-379, 783-811`.
  - **Evidence:** `/api/control/start`, `/pause`, and `/stop` only update `app.state.control_mode` string; neither `TaskOrchestrator`, `SecurityManager`, nor `input_control` checks it.
  - **User Impact:** Clicking Pause or returning control to user in the UI does not pause running tasks or block `mouse_op`/`keyboard_op` execution.
  - **Recommendation:** Wire `control_mode` checks into `TaskOrchestrator` and `input_control` / `vision_input`.
  - **Dependencies:** `[BE-H03]`.

- **[BE-H03] No Physical Input Interruption & Unchecked Win32 Input Return Values**
  - **Location:** `backend/engines/input_control.py:150-327`.
  - **Evidence:** `input_control` only checks `_emergency_stop_checker()` (software flag). There is no detection of physical mouse movement/keypresses during automation, and `SendInput()` / `SetCursorPos()` return values (`0` when blocked by UIPI/elevated windows or lock screen) are ignored.
  - **User Impact:** User moving the physical mouse or pressing keys cannot interrupt active automation (R3 Test 6 requirement), and automation targeting elevated Windows apps silently reports `{"ok": True}` while doing nothing.
  - **Recommendation:** Add cursor-drift / physical key-state / hook monitoring during multi-step input actions to yield control on user input, and check `SendInput`/`SetCursorPos` return values to surface permission errors.
  - **Dependencies:** `[BE-H02]`.

- **[BE-H04] `TaskOrchestrator._lock` Held Across Blocking Execution**
  - **Location:** `backend/app/orchestrator.py:79-162` (`run_until_pause_or_done`), `main.py:390, 570`.
  - **Evidence:** `with self._lock:` wraps the entire step-execution `while` loop, including blocking `subprocess`, `time.sleep` (up to 5s in `app_control`), `requests` (up to 30s in `local_ai`), and `ws`/`http` queries calling `orchestrator.list_tasks()`.
  - **User Impact:** While any task runs, `/api/health`, `/api/tasks`, `/api/control/status`, and `/api/emergency-stop` response times block until the active step completes.
  - **Recommendation:** Release `self._lock` during `self.security.execute_action()` calls (locking only state reads/transitions) and run multi-step/long tasks asynchronously via background worker tasks.
  - **Dependencies:** None.

- **[BE-H05] Stale Running Backend Server Process & Missing Phase 2 `/api/system/metrics` on Live Port `8000`**
  - **Location:** Runtime process PID `5876` on `127.0.0.1:8000` vs `backend/app/main.py:757-781`.
  - **Evidence:** Live `GET http://127.0.0.1:8000/api/system/metrics` returned `404 Not Found` and `GET /openapi.json` omitted `/api/system/metrics`, even though `main.py:757` defines it.
  - **User Impact:** Any frontend or desktop client talking to the running backend instance fails to fetch `/api/system/metrics` until the backend process is restarted with the current code.
  - **Recommendation:** Restart the backend service cleanly during deployment/testing and verify `/openapi.json` includes `/api/system/metrics` and `/ws/system`.
  - **Dependencies:** None.

- **[BE-H06] Silent `{"ok": False}` Engine Failures Marked Successful by Orchestrator & REST Routes**
  - **Location:** `backend/app/orchestrator.py:133-136`, `backend/app/main.py:462-463, 741-743, 845-862, 874-875, 890-891`.
  - **Evidence:** `close_application` (`app_control.py:662`), `scrape_url` (`web_bridge.py:144`), `generate_document` research mode (`doc_gen.py:367`), and `voice_engine.{transcribe_audio,speak_text}` (`voice_engine.py:237, 300`) return `{"ok": False, "error": ...}` instead of raising. `TaskOrchestrator` marks them `StepState.DONE` / `TaskState.COMPLETED`, `/api/apps/close` logs `status="ok"`, and `/api/voice/*` returns HTTP 200.
  - **User Impact:** Failed operations appear successful in task status, chat replies, and activity logs.
  - **Recommendation:** Have `TaskOrchestrator` inspect `isinstance(result, dict) and result.get("ok") is False` to mark step/task `FAILED`, and map `{"ok": False}` in direct REST handlers to appropriate `4xx/5xx` HTTP codes and `"failed"` activity entries.
  - **Dependencies:** None.

- **[BE-H07] `NLU` Routes Dotted App Names & Bare Domains to `open_file` (`FileNotFoundError`)**
  - **Location:** `backend/app/nlu.py:375, 482-504`.
  - **Evidence:** `if re.search(r"([\\/]|^[a-zA-Z]:|\.[a-zA-Z0-9]{1,6}$)", target)` classifies `"open notepad.exe"`, `"open Paint.NET"`, and `"open google.com"` as `open_file`, which resolves against CWD and raises `FileNotFoundError`.
  - **User Impact:** Common natural commands like `"open notepad.exe"` or `"open google.com"` fail instead of launching the app or opening the URL.
  - **Recommendation:** Route `.exe`/known app names to `open_app` and domain-like strings (`example.com`) to `browse_web` before `open_file`.
  - **Dependencies:** None.

### Medium

- **[BE-M01] `Settings.offline_only`, `confirm_destructive`, `performance_mode`, `voice_enabled`, and `voice_mic` Unenforced**
  - **Location:** `backend/app/models.py:198-211`, `backend/app/main.py:189-208, 845-892`, `backend/engines/web_bridge.py`.
  - **Evidence:** `offline_only` (default `True`) never blocks `/api/web/{status,open,scrape}` or `doc_gen` research URLs; `confirm_destructive` and `performance_mode` are never read; `_handle_create_doc` ignores `settings.local_ai_model`, `num_ctx`, `local_ai_url`, `local_ai_enabled`; voice routes ignore `voice_enabled` and `voice_mic`.
  - **User Impact:** Privacy/offline guarantees (`offline_only=True`) and model/voice preferences in Settings do not take effect.
  - **Recommendation:** Enforce `offline_only` in `web_bridge`/`SecurityManager`, forward AI/voice settings in `_handle_create_doc` and `/api/voice/*`, and apply `performance_mode` to caching/AI context defaults.

- **[BE-M02] `app_control` Discovery Cache Ignores `include_uwp` Flag & Loose Launch Verification**
  - **Location:** `backend/engines/app_control.py:294-295, 498, 536, 614-649`.
  - **Evidence:** `_DISCOVERY_CACHE` is unkeyed by `include_uwp`. `_verify_launch` accepts any new PID with a new visible window (`pid not in baseline_pids`) regardless of title/app name, while `calc.exe` -> `CalculatorApp.exe` is missing from `expected_names` in the `already_running` fallback, and `close_application` cannot close UWP process names (`CalculatorApp.exe`, `WindowsCamera.exe`).
  - **User Impact:** Discovery results can be stale across `include_uwp` toggles; unrelated popup windows can cause false-positive launch verification; closing UWP apps by friendly name fails.
  - **Recommendation:** Key `_DISCOVERY_CACHE` by `include_uwp`, tighten window/process matching in `_verify_launch`, map known UWP process names (`CalculatorApp.exe`, `WindowsCamera.exe`), and consult `app_registry` in `close_application`.

- **[BE-M03] `POST /api/apps/open` Duplicates & Misrepresents Activity Events**
  - **Location:** `backend/app/main.py:733-737` vs `main.py:124-149`.
  - **Evidence:** `_handle_open_app` already records `APPLICATION_SEARCH_STARTED`, `APPLICATION_FOUND`, and `APPLICATION_LAUNCH_SUCCESS` / `APPLICATION_LAUNCH_UNCONFIRMED`. `apps_open` additionally records `"app_launch"` with `status="ok"` even when `res["verified"] is False`.
  - **User Impact:** Duplicate activity entries and false `"Launched"` logs on unconfirmed launches.
  - **Recommendation:** Remove the redundant `record_activity` in `apps_open` or reflect `res["verified"]` accurately.

- **[BE-M04] `TaskOrchestrator` Loses Tasks Across Restarts & Leaks Memory Unboundedly**
  - **Location:** `backend/app/orchestrator.py:30`, `backend/app/main.py:515-524`.
  - **Evidence:** `orchestrator._tasks` starts empty on startup (14 rows exist in `vora.db` `task_history` that `/api/tasks` cannot see) and never prunes completed tasks.
  - **User Impact:** Task history disappears after restart, and long-running instances accumulate unbounded task objects in RAM.
  - **Recommendation:** Load recent tasks from `db.list_tasks()` on startup or fall back to `db` in `list_tasks`/`get_task`, and cap in-memory retention.

- **[BE-M05] Security Path/SSRF & `requirements.txt` Gaps**
  - **Location:** `backend/app/security.py:34-45, 68-74, 188-193, 217-222`; `backend/requirements.txt`.
  - **Evidence:** `screenshot.save_path` lacks `_validate_file_write`; `C:\` root is not blocked by `_PROTECTED_PREFIXES`; `_validate_url` permits `127.0.0.1`/private IPs; `requests` and `send2trash` are omitted from `backend/requirements.txt` while unused `httpx` is listed.
  - **User Impact:** Potential local SSRF/path-safety gaps and broken fresh installs if `requests` is not already installed.
  - **Recommendation:** Attach `_validate_file_write` to `screenshot`, block drive roots on destructive ops, add `requests` and `send2trash` to `requirements.txt` (removing unused `httpx` or migrating to it).

- **[BE-M06] `Database.search_memory` Truncates Before Filtering & No SQLite WAL/Shutdown Close**
  - **Location:** `backend/app/db.py:32-38, 622-712`.
  - **Evidence:** `messages` and `task_history` apply `LIMIT 200` before Python substring matching; `db.close()` is never wired to FastAPI shutdown; no `PRAGMA journal_mode=WAL`.
  - **User Impact:** Older memory entries beyond 200 rows are unsearchable.
  - **Recommendation:** Push `LIKE` filtering and `LIMIT` into SQL queries, enable WAL + `busy_timeout`, and close `db` in FastAPI lifespan shutdown.

- **[BE-M07] Piper TTS Never Plays Audio & `/api/health` Misleads on `voice_available`**
  - **Location:** `backend/engines/voice_engine.py:357-377`, `backend/app/main.py:403-410`.
  - **Evidence:** Piper TTS generates a temporary `.wav` file and deletes it in `finally:` without playback. `/api/health` sets `voice_available = stt_available or tts_available`, reporting `true` even when STT and microphones are unavailable.
  - **User Impact:** Piper backend succeeds silently with no audio output; health status overstates voice readiness.
  - **Recommendation:** Play generated WAV in Piper TTS (e.g., `winsound.PlaySound` on Windows) and expose separate `stt_available`/`tts_available` or require both when advertising full voice readiness.

- **[BE-M08] `doc_gen.py` ReportLab XML-Escape Bug & Minimal PDF Latin-1 Loss**
  - **Location:** `backend/engines/doc_gen.py:216, 316-327`; `backend/app/main.py:865-871`.
  - **Evidence:** `_write_pdf` escapes `para` (`321-323`) but passes unescaped `title` and `heading` to `reportlab.platypus.Paragraph`; `_write_minimal_pdf` encodes to `latin-1` (`errors="replace"`). `/api/docs/list` (`main.py:871`) returns incompatible dict shapes between `fs_docs` and `db_docs`.
  - **User Impact:** Titles/headings with `&` or `<` crash ReportLab PDF generation; non-Latin-1 characters turn into `?` in fallback PDFs; `/api/docs/list` schema shifts when `output_dir` becomes non-empty.
  - **Recommendation:** Escape `title`/`heading` in `_write_pdf` and unify `docs_list` response schema.

### Low

- **[BE-L01] Orphaned / Dead Code & Stubs:** `desktop_vision.inspect_ui_elements()` (`desktop_vision.py:206`), `file_manager.get_metadata()` (`file_manager.py:104`), `local_ai.unload_model()` (`local_ai.py:228`), `scrapper.scrape_from_web()` (unused by FastAPI; duplicated by `web_bridge._fetch_clean_html`), `backend/file_creation/choice.py` (2-line comment), and empty `backend/machine_learning/`.
- **[BE-L02] `NLU` Substring `"ai"`/`"research"` False Positives (`nlu.py:337`):** Words like `"Taiwan"`, `"email"`, or `"explain"` inside a document title trigger `ai` mode instead of `fast` mode.
- **[BE-L03] `system_monitor` Concurrent Delta Contention & Silent Active-Window Error (`system_monitor.py:48-74, 126-127`):** Global `_net_prev` is shared across REST and multiple WebSocket clients; `active_window()` exceptions are silently dropped.
- **[BE-L04] `web_bridge` / `storage.py` JSONL Extension & No-Op Re-Scrape (`storage.py:11, 84-85`):** `scraped_data.json` stores JSON Lines (not valid JSON, with legacy `repr` data on line 1), and re-scraping a URL never updates stale content.

---

## 5. Summary Verdict by Backend Subsystem

| Subsystem | Wiring | Execution Reality | Primary Gap |
| :--- | :--- | :--- | :--- |
| App Control (`app_control.py`, `/api/applications*`, `/api/apps*`) | Wired | Real Windows discovery & launch | Discovery cache key bug, loose launch verification, UWP close mismatch, duplicate `/api/apps/open` logging |
| System Monitor (`system_monitor.py`, `/api/system/metrics`, `/ws/system`) | Wired in source | Real `psutil` + `active_window` | **Stale live process PID 5876 returns 404**; shared global `_net_prev`; initial `cpu_percent=0.0` |
| File Manager (`file_manager.py`, `/api/files/*`) | Wired | Real local FS operations | **`rename`, `move`, `delete` 100% broken (HTTP 403 `_confirmed` bug)**; `organize` bypasses confirmation |
| Input Control (`input_control.py`, `/api/vision/input`) | Wired | Real Win32 `user32` calls | **No physical input interruption**; confirmation bypassed on REST; ignores `SendInput`/`SetCursorPos` failures |
| Desktop Vision (`desktop_vision.py`, `/api/vision/*`) | Partial | Real screenshot & window list | `inspect_ui_elements` orphaned; OCR packages absent |
| NLU & Local AI (`nlu.py`, `local_ai.py`, `/api/chat`) | Wired | Deterministic 18 intents real; Ollama HTTP real | **`local_ai` NLU fallback broken (`"action"` vs `"action_id"`)**; `.exe`/domain routing bugs |
| Orchestrator & Security (`orchestrator.py`, `security.py`) | Wired | Real allowlist & task approval state machine | Lock held across blocking I/O; tasks not reloaded on restart; `control_mode` & `offline_only` unenforced |
| Persistence (`db.py`, `vora.db`) | Wired | Real SQLite persistence | **Duplicate `record_activity` methods orphan `activity_events`**; `search_memory` pre-filter truncation |
| Doc Gen (`doc_gen.py`, `/api/docs/*`) | Wired | Real TXT/DOCX/PDF generation | Ignores AI settings; ReportLab title/heading unescaped; inconsistent `docs/list` schema |
| Voice (`voice_engine.py`, `/api/voice/*`) | Wired | Real Windows SAPI TTS; STT optional | STT deps missing; Piper doesn't play audio; HTTP 200 on failure; ignored `voice_mic`/`voice_enabled` |
| Web Bridge (`web_bridge.py`, `web_scrapping/*`) | Wired | Real HTTP scrape & browser open | Ignores `offline_only`; duplicates `scrapper.py`; HTTP 200 on scrape failure |
