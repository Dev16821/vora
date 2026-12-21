# VORA — Windows Integration Audit (`R3`)

**Audit Date:** 2026-12-18 (UTC `2026-12-18T13:38:26Z` – `13:45:00Z`)  
**Auditor:** Agent 4 — Windows Integration Auditor  
**Workspace:** `c:\Users\Deviprasad\Desktop\projects\VORA`  
**Environment:** Windows (OS DPI scaling 125% — logical `1536x864`, physical `1920x1080`), Python `3.12.10` (`C:\Users\Deviprasad\AppData\Local\Programs\Python\Python312\python.exe`), `psutil 7.2.2`, `pywin32` (`win32gui`, `win32process`, `win32api`, `win32con`, `win32com`), `Pillow 13.0.0`, `FastAPI 0.168.1`, `uvicorn 0.57.0`. Missing optional packages: `uiautomation`, `mss`, `pytesseract`, `playwright`, `selenium`.

---

## 1. Executive Summary & Server Environment Note

1. **Stale Pre-Existing Backend on `:8000` (`PID 5876`):**  
   `uvicorn` PID `5876` (`127.0.0.1:8000`) started at `2026-12-18T18:45:42` local (`13:15:42Z`), **before** later workspace edits to `backend/app/main.py` (`18:48:48`) and `backend/engines/system_monitor.py` (`18:51:06`). Probing `http://127.0.0.1:8000/openapi.json` confirmed 42 paths and **missing** `/api/system/metrics` (returning `HTTP 404` both directly and via Vite `:3000` proxy).
2. **Isolated Ephemeral Test Server (`127.0.0.1:8021`) + Read-Only Live `:3000` DOM Verification:**  
   To test the exact current repository code without mutating `backend/data/vora.db` or disturbing `PID 5876` / Vite `PID 10428`, live E2E mutations were executed against an ephemeral `uvicorn` instance on `127.0.0.1:8021` backed by a scratch copy of `vora.db`, while frontend DOM rendering on `http://127.0.0.1:3000/#/apps` and `/#/activity` was verified read-only via headless Microsoft Edge (`msedge.exe --headless=new --dump-dom`).
3. **Core Finding:**  
   Basic Win32 alias launching (`Open Notepad` via Chat/NLU/Orchestrator) and `ApplicationFrameHost` UWP launching via `explorer.exe shell:AppsFolder\...` work for happy-path cases, and emergency stop (`POST /api/emergency-stop`) reliably blocks subsequent tasks and `/api/vision/input` (`HTTP 423`). However, **7 High/Critical Windows integration flaws** exist:
   - `POST /api/vision/input` (`backend/app/main.py:826-835`) bypasses `PermissionLevel.CONFIRM` (`require_confirm=False` default) and executes mouse/keyboard calls even when `control_mode == "USER_CONTROL"`.
   - Windows DPI scaling mismatch (`input_control.get_screen_bounds()` returns logical `0..1535 x 0..863` while `desktop_vision.capture_screenshot()` captures physical `1920x1080`).
   - Physical user input interruption (mouse/keyboard takeover detection) is **NOT IMPLEMENTED** anywhere in the codebase.
   - `Database.record_activity` and `Database.list_activities` are defined **twice** in `backend/app/db.py` (`336-371` vs `528-589`), making `activity_events` dead (`0 rows`) and causing `/api/activities` to omit top-level `application`, `task_id`, `timestamp`, and `error` fields expected by `Activity.tsx`.
   - Windows 11 stub-launched UWP apps (`calc.exe` -> `CalculatorApp.exe`, `Settings` -> `SystemSettings.exe`) break `close_application` (`HTTP 400`) and multi-window `ApplicationFrameHost.exe` PID tracking (`_get_window_titles_by_pid` stores only one title per PID).
   - App discovery omits Registry `Uninstall` keys, `Program Files` scanning, `.url` Start Menu entries, and `.lnk` COM/target resolution.
   - `Ctrl+Shift+X` emergency stop hotkey is browser/Vite-window scoped (`window.addEventListener('keydown', ...)` in `frontend/src/App.tsx:116`), **not** an OS-level global Windows hotkey, so it does not trigger when another Windows app has focus.

---

## 2. Static & Runtime Verification of Windows Integration Modules

| Subsystem | Module / Function | Verified Behaviour | Gaps / Limitations |
|---|---|---|---|
| **Installed App Discovery** | `app_control.discover_installed_applications` (`backend/engines/app_control.py:288-354`) | **VERIFIED** (`137` apps discovered in `0.754s`: `55` shortcut, `31` UWP, `51` win32). Merges `KNOWN_APP_ALIASES` (via `shutil.which` + 5 `KNOWN_WINDOWS_PATHS`), Registry `App Paths` (`HKLM`/`HKCU`), Start Menu `.lnk`, and `powershell Get-StartApps`. 60s TTL cache (`_DISCOVERY_TTL_SECONDS`). | Does **not** scan Registry `Uninstall` keys (`40` installed entries found independently; `33` not matched by exact name, e.g., `Git`, `Antigravity 2.40.0`), `Program Files` / `Program Files (x86)`, or Start Menu `.url` files (`3` `.url` files ignored). Deduplicates strictly by `display_name.lower()` (`_add`), silently dropping `9` duplicate-named `.lnk` entries and shadowing UWP `Notepad`/`Calculator` behind Win32 stubs. |
| **Start Menu Shortcut Resolution** | `_find_start_menu_shortcuts` / `_find_start_menu_shortcut` (`app_control.py:170-204`) | **VERIFIED** recursively walks `%APPDATA%\...\Start Menu\Programs` and `%ProgramData%\...\Start Menu\Programs` for `.lnk` files (`64` found). Exact match then substring match on stem; launches via `os.startfile(target)`. | Does **not** parse `.lnk` targets, arguments, working dir, or icons (neither via `win32com.client` nor binary `.lnk` parser). Ignores `.url` shortcuts. Duplicate shortcut names across User vs ProgramData are dropped. |
| **Win32 & UWP Launching + Verification** | `open_application`, `_verify_launch`, `_get_window_titles_by_pid` (`app_control.py:99-121, 469-611`) | **VERIFIED** Win32 (`os.startfile` / `Popen(..., shell=False)`) and UWP (`explorer.exe shell:AppsFolder\<AppID>`). `_verify_launch` polls `0.25s` intervals up to `2.5s` (Win32) / `5.0s` (UWP), excluding `explorer.exe` `spawned_proc.pid` for UWP (`line 510`). | 1) `_get_window_titles_by_pid` maps `pid -> single title` (`if pid not in titles`), dropping secondary UWP windows under shared `ApplicationFrameHost.exe` (`PID 20608`).<br>2) `os.startfile` returns no `Popen` handle (`spawned_proc=None`), so immediate child exit codes are unchecked.<br>3) Windows 11 `notepad.exe` & `calc.exe` stubs exit after spawning `Notepad.exe` / `CalculatorApp.exe`, returning stale stub PIDs (`25884`, `24888`) and `window_title=""`.<br>4) When `_verify_launch` returns `verified: False` (`unconfirmed_after_timeout`), `open_application` still returns `ok: True` and `TaskOrchestrator` marks the task `completed` (`100%`). |
| **Process Listing & Closing** | `list_running_apps`, `close_application` (`app_control.py:124-156, 614-677`) | **VERIFIED** `list_running_apps` enumerates processes via `psutil` (`171` returned live) with `memory_mb` and `window_title`. `close_application` blocks `PROTECTED_SYSTEM_PROCESSES` (`svchost`, `lsass.exe`) and runs `taskkill /IM <proc> [/F]` without shell. | 1) `list_running_apps` omits `cpu` % (frontend `Apps.tsx:75` renders `0% CPU` for every running app).<br>2) `close_application` fails (`HTTP 400`) for UWP / alias-mismatch apps (`Calculator` -> `CalculatorApp.exe`, `Settings` -> `SystemSettings.exe`, `Camera` in `vora.db`).<br>3) `explorer.exe` is in `KNOWN_APP_ALIASES` (`line 41`) but **missing** from `PROTECTED_SYSTEM_PROCESSES` (`lines 19-33`), risking killing the Windows shell. |
| **Active App & Window Detection** | `desktop_vision.active_window`, `list_windows`, `inspect_ui_elements`, `capture_screenshot` (`backend/engines/desktop_vision.py:65-280`) | **VERIFIED** `GetForegroundWindow` + `GetWindowThreadProcessId` + `psutil.Process.name()` returns accurate window title, `hwnd`, `pid`, `process_name`, `rect`. `capture_screenshot` falls back to `PIL.ImageGrab` (`1920x1080`) because `mss` is absent. `inspect_ui_elements` falls back to `win32gui.EnumChildWindows` because `uiautomation` is absent (`5` elements sampled). | For UWP foreground windows, `GetWindowThreadProcessId` returns `ApplicationFrameHost.exe` rather than the child UWP app process (`CalculatorApp.exe` / `SystemSettings.exe`) because `ApplicationFrameWindow` child window inspection is not performed. Tesseract OCR unavailable (`pytesseract` missing). |
| **System Monitoring** | `system_monitor.get_system_metrics` (`backend/engines/system_monitor.py:87-150`) | **VERIFIED** on `:8021` (code-current): CPU `14.3%`, RAM `8.6 / 15.34 GB (56.0%)`, Disk `104.65 / 475.78 GB (22.0%)`, Battery `96.0% (charging=True)`, active window metadata. Zero background threads when idle; `/ws/system` loops at `interval` (`0.5s–10.0s`). | Pre-existing `:8000` (`PID 5876`) lacks `/api/system/metrics` and `/ws/system` (returns `404`). Non-blocking `psutil.cpu_percent(interval=None)` returns `0.0%` on first process call (`ephemeral_health`). |
| **Mouse & Keyboard Control** | `input_control.py` (`backend/engines/input_control.py:1-327`), `main.py:826-835`, `security.py:95-100` | **VERIFIED** `SetCursorPos`, `mouse_event`, `SendInput` (Unicode), `keybd_event`, bounds validation (`_validate_coordinates`), and emergency stop callback (`_check_emergency_stop` -> `RuntimeError` -> `HTTP 503`/`423`). | 1) **Security bypass:** `/api/vision/input` (`main.py:835`) omits `require_confirm=True`, executing `CONFIRM`-level mouse/keyboard ops immediately even in `USER_CONTROL` mode.<br>2) **DPI mismatch:** `GetSystemMetrics` (`0..1535 x 0..863`) disagrees with `1920x1080` screenshots.<br>3) **No physical input interruption:** zero matches for `GetLastInputInfo`, `SetWindowsHookEx`, `WH_MOUSE`, or `WH_KEYBOARD`.<br>4) `InputActionRequest` drops `button` param (`main.py:834`). |
| **Permissions, UAC, Error Contracts** | `_validate_app_query`, `SecurityManager`, `_run_guarded` (`app_control.py:159-167`, `security.py:60-66,297-325`, `main.py:621-639`) | **VERIFIED** shell metacharacters (`notepad & calc`), empty queries, and raw paths (`C:\Windows\...`) are rejected cleanly (`ValueError` / `SecurityError` `HTTP 403`). | UAC elevation (`WinError 740`), missing apps (`FileNotFoundError`), and `RuntimeError` are mapped inconsistently (`FileNotFoundError` -> `HTTP 400`, `RuntimeError` -> `HTTP 503`), with **no** UAC/elevation-specific error classification (`ShellExecute` / `runas` / `740` absent). |

---

## 3. Five-State Launch Lifecycle Tracking (Static + Live Evidence)

VORA does **not** expose an explicit 5-state lifecycle enum/tracker in API responses; instead, it splits lifecycle telemetry across `activity_log` events (written in `backend/app/main.py:72-150`) and the synchronous `_verify_launch` return dictionary (`backend/engines/app_control.py:469-611`). Observed transitions across Win32, Windows 11 Stub-UWP, and Direct UWP (`AppsFolder`):

| Lifecycle Stage | Code Location & Telemetry Emitted | Test A: `Open Notepad` (Chat -> Win32 Alias -> Win11 Stub) | Test B: `calculator` (`/api/applications/launch` -> `calc.exe` Stub -> UWP) | Test C: Direct UWP `Microsoft.WindowsCalculator_8wekyb3d8bbwe!App` | Historical `vora.db`: `open setting` (`task-a4d238d0da`) |
|---|---|---|---|---|---|
| **1. `discovered`** | `resolve_application()` (`app_control.py:356-448`) + `activity_log` `APPLICATION_SEARCH_STARTED` & `APPLICATION_FOUND` | `KNOWN_APP_ALIASES['notepad']` -> `C:\WINDOWS\system32\notepad.exe` (`win32`). Logged `APPLICATION_SEARCH_STARTED` & `APPLICATION_FOUND` (`13:41:31.012Z`, `13:41:31.132Z`). | `KNOWN_APP_ALIASES['calculator']` -> `C:\WINDOWS\system32\calc.exe` (`win32`). Logged `APPLICATION_FOUND` (`13:41:32.755Z`). | `extra_aliases` UWP AppID `Microsoft.WindowsCalculator_8wekyb3d8bbwe!App` (`uwp`). | `Get-StartApps` -> `Settings` (`uwp`, `windows.immersivecontrolpanel_...`). |
| **2. `launch requested`** | `open_application()` (`app_control.py:582-589`): `uwp_appsfolder`, `startfile`, or `popen` | `method="startfile"` (`os.startfile("C:\\WINDOWS\\system32\\notepad.exe")`). | `method="startfile"` (`os.startfile("C:\\WINDOWS\\system32\\calc.exe")`). | `method="uwp_appsfolder"` (`Popen(["explorer.exe", "shell:AppsFolder\\..."])`). | `method="uwp_appsfolder"` (`explorer.exe` `PID 30372`). |
| **3. `process created`** | `_verify_launch()` (`app_control.py:506-524`) scans `psutil.process_iter` for new PID matching `expected_names` | Transient stub `Notepad.exe` `PID 25884` detected **first**; real child `Notepad.exe` `PID 9880` (`ppid=25884`) created milliseconds later (`create_time 1797601291.187`). | Transient stub `calc.exe` `PID 24888` detected **first** and exited; real UWP `CalculatorApp.exe` `PID 22964` (`ppid=4460`) spawned independently. | `CalculatorApp.exe` `PID 1812` created (`explorer.exe` `spawned_proc.pid` explicitly skipped at `line 510`). | `explorer.exe` `PID 30372` exited after handoff; `SystemSettings.exe` hosted under existing `ApplicationFrameHost.exe`. |
| **4. `window detected`** | `_verify_launch()` (`app_control.py:495-504`) polls `_get_window_titles_by_pid()` | **MISSED by `_verify_launch`:** `window_title=""` returned on `PID 25884`. Real window `hwnd=1379600`, `pid=9880`, `"Untitled - Notepad"` observed via `EnumWindows`. | **MISSED by `_verify_launch`:** `window_title=""` returned on `PID 24888`. Real window `hwnd=724272`, `pid=20608` (`ApplicationFrameHost.exe`), `"Calculator"` observed via `EnumWindows`. | `verification_detail="new_window"`, `window_title="Calculator"`, `pid=1812` (caught during UWP reparenting before window settled under `ApplicationFrameHost.exe` `PID 20608`). | **MISSED:** `ApplicationFrameHost.exe` `PID 20608` already existed in `baseline_windows`; returned `window_title=""`. |
| **5. `verified`** | `open_application()` returns `verified: bool`, `verification_detail`; `main.py:130-149` logs `APPLICATION_LAUNCH_SUCCESS` / `UNCONFIRMED` | `verified: True`, `verification_detail: "new_process"` (stale stub PID `25884`, `window_title=""`). Logged `APPLICATION_LAUNCH_SUCCESS` (`13:41:31.142Z`). | `verified: True`, `verification_detail: "new_process"` (stale stub PID `24888`, `window_title=""`). Logged `APPLICATION_LAUNCH_SUCCESS` (`13:41:32.764Z`). **Then `close` failed with HTTP 400!** | `verified: True`, `verification_detail: "new_window"` in `0.514s`. | `verified: False`, `verification_detail: "unconfirmed_after_timeout"`. Logged `APPLICATION_LAUNCH_UNCONFIRMED` (`stopped`), yet task marked `completed (100%)`! |

---

## 4. Live End-to-End Test Results (Tests 1, 2, 3, 5, 6)

### E2E Test 1 — Application Discovery in Frontend & Backend
- **Status:** **PARTIALLY WORKING**
- **Commands & Requests Executed:**
  1. `GET http://127.0.0.1:8000/api/apps` and `GET http://127.0.0.1:8021/api/apps` -> **`HTTP 404`** (`{"detail":"Not Found"}`). Note: The documented/assumed `/api/apps` route does not exist; discovery is served at `GET /api/applications` and `GET /api/apps/installed`.
  2. `GET http://127.0.0.1:8021/api/applications` -> **`HTTP 200`**, `total: 137` (`"Administrative Tools"` shortcut, `"AMD Software"` uwp, `"Notepad"` win32, etc.).
  3. `GET http://127.0.0.1:8021/api/apps/installed?q=notepad` -> **`HTTP 200`**, `total: 1` (`{"display_name": "Notepad", "aliases": ["notepad", "notepad.exe"], "application_type": "win32", "launch_identifier": "C:\\WINDOWS\\system32\\notepad.exe"}`).
  4. `GET http://127.0.0.1:8021/api/apps/running` -> **`HTTP 200`**, `171` running entries (`169` on `:8000`).
  5. Headless Edge DOM inspection of `http://127.0.0.1:3000/#/apps` (`msedge.exe --headless=new --virtual-time-budget=5000 --dump-dom ...`, `270,866` bytes):
     - Observed rendered text: `"Online"`, `"Installed 137"`, `"Processes 17"`, `"Installed applications 17 running"`, `"C WIN32 Calc system Launch"`, `"C WIN32 Calculator system Launch"`, `"C UWP Camera system Launch"`, `"A running Antigravity system · 0% CPU · 56 MB Close"`, `"C running Code system · 0% CPU · 96 MB Close"`.
- **Discrepancies Found:**
  - Every running card displays **`0% CPU`** because `app_control.list_running_apps()` does not compute or return `cpu`.
  - `Apps.tsx:68` uses substring matching (`String(r.name ?? '').toLowerCase().includes(key)`), creating false running positives for short app names, and its top input (`Launch app (e.g. notepad)…`) directly launches on `Enter` rather than filtering the 137-card grid.
  - `Apps.tsx:42-88` fetches `installed()` and `running()` once on mount with **no** refresh button or periodic sync.

### E2E Test 2 — Application Launching (`"Open Notepad"` End-to-End + Calculator Comparison)
- **Status:** **PARTIALLY WORKING** (Notepad launches and closes cleanly, but reported PID/window metadata is stale and UI/activity updates have accuracy bugs; UWP Calculator close fails)
- **Exact Requests, Timestamps & Observed Evidence (`:8021` + Windows `psutil`/`win32gui`):**
  1. **Baseline check:** `baseline_notepad_pids = []` (no user Notepad running).
  2. **Chat NLU/Orchestrator Launch:** `POST http://127.0.0.1:8021/api/chat` with `{"message": "Open Notepad", "execute": true, "use_ai_fallback": false}` -> **`HTTP 200`** at `2026-12-18T13:41:31.182365+00:00`:
     - NLU: `intent="open_app"`, `confidence=0.93`, `source="deterministic"`, `requires_approval=false`.
     - Task `task-f5762f858f`: `status="completed"`, `progress=100`, `reply="Completed: Launch Notepad"`.
     - Step result: `method="startfile"`, `target="C:\\WINDOWS\\system32\\notepad.exe"`, `verified=true`, `verification_detail="new_process"`, `pid=25884`, `process_name="Notepad.exe"`, `window_title=""`.
  3. **Independent Windows Observation (`+0.8s`):**
     - `psutil` detected `Notepad.exe` **`PID 9880`** with `ppid=25884` (`create_time=1797601291.1871102`).
     - `win32gui.EnumWindows` detected visible window `hwnd=1379600`, `pid=9880`, title **`"Untitled - Notepad"`**.
     - `GET /api/system/active-window` & `GET /api/system/metrics` returned foreground window `"VORA — Voice Operated Responsive Assistant - Brave"` (`brave.exe`, `pid=11708`), proving Notepad did not steal or retain foreground focus (or Brave remained foreground in this session).
  4. **SQLite Activity Logging (`vora_e2e.db`):**
     - `activity_events`: **`0` rows** (unused table).
     - `activity_log`: 4 entries recorded for the single launch: `COMMAND_RECEIVED` (`running`), `APPLICATION_SEARCH_STARTED` (`running`), `APPLICATION_FOUND` (`success`), `APPLICATION_LAUNCH_SUCCESS` (`success`), `chat` (`completed`).
  5. **Clean Teardown:** `POST http://127.0.0.1:8021/api/apps/close` with `{"app_name": "notepad"}` -> **`HTTP 200`**: `{"ok": true, "process_name": "Notepad.exe", "closed_pids": [9880], "message": "SUCCESS: Sent termination signal to the process \"Notepad.exe\" with PID 9880."}`. Verified `notepad_procs_after_close == []`.
  6. **Calculator Sub-Test (`POST /api/applications/launch`, `{"app_name": "calculator"}`):**
     - Launch returned `HTTP 200`, `verified=true`, `pid=24888` (`calc.exe`), `window_title=""`.
     - Real Windows state: `CalculatorApp.exe` (`PID 22964`) + `ApplicationFrameHost.exe` (`PID 20608`, title `"Calculator"`).
     - `POST /api/apps/close` with `{"app_name": "calculator"}` -> **`HTTP 400`** (`"No running application found matching: calculator"`), leaving `CalculatorApp.exe` (`PID 22964`) running until terminated by our test harness cleanup.

### E2E Test 3 — Missing Application Handling
- **Status:** **VERIFIED (with HTTP Status Code Issue)**
- **Exact Requests & Observed Responses:**
  1. **Via Chat (`POST /api/chat`):** `{"message": "Open NonExistentVoraApp12345", "execute": true, "use_ai_fallback": false}` -> **`HTTP 200`** (`2026-12-18T13:41:34.364862+00:00`):
     - `intent: "open_app"`, `reply: "Failed: Application 'NonExistentVoraApp12345' is not installed or could not be found."`
     - `task.status: "failed"`, `task.progress: 0`, `task.error: "Application 'NonExistentVoraApp12345' is not installed or could not be found."`
     - `activity_log` recorded `COMMAND_RECEIVED` (`running`), `APPLICATION_SEARCH_STARTED` (`running`), `APPLICATION_NOT_FOUND` (`status="failed"`, `metadata.error=...`), and `chat` (`status="failed"`).
  2. **Via Direct App Endpoint (`POST /api/applications/launch`):** `{"app_name": "NonExistentVoraApp12345"}` -> **`HTTP 400`** (`{"detail": "Application 'NonExistentVoraApp12345' is not installed or could not be found."}`). Logged `APPLICATION_SEARCH_STARTED` + `APPLICATION_NOT_FOUND` in `activity_log`.
     - Note: `FileNotFoundError` is caught by the generic `except Exception` in `main.py:637` and mapped to `400 Bad Request` rather than `404 Not Found`.
  3. **Unsafe Shell Characters (`POST /api/applications/launch`):** `{"app_name": "notepad & calc"}` -> **`HTTP 403`** (`{"detail": "app_name contains disallowed shell characters."}`).
  4. **Frontend `Apps.tsx:121-125`:** Catches rejected `appsApi.launch` promise and displays a red `failed` banner (`Failed to run <name>`) and error toast. *(Note: UI banner text was verified by static code inspection; interactive form submission was not driven in headless Edge DOM dump.)*

### E2E Test 5 — Activity Session Accuracy & Live UI Updates
- **Status:** **BROKEN / PARTIALLY WORKING**
- **Exact Requests & Observed Evidence:**
  1. **Missing Endpoints / Tables:**
     - `GET http://127.0.0.1:8021/api/activity` -> **`HTTP 404`**
     - `GET http://127.0.0.1:8021/api/activity/summary` -> **`HTTP 404`**
     - `activity_sessions` table -> **Does not exist** in `backend/data/vora.db` (`tables = ['conversations', 'messages', 'website_registry', 'app_registry', 'preferences', 'generated_documents', 'task_history', 'activity_events', 'activity_log']`).
  2. **Duplicate Method Shadowing in `backend/app/db.py`:**
     - `Database.record_activity` (lines `336-357`) and `Database.list_activities` (lines `359-371`) target `activity_events`, but are **overwritten** by duplicate definitions at lines `528-564` and `566-589` targeting `activity_log`.
     - Live proof: `sqlite_activity_events_count == 0` in both `backend/data/vora.db` (`37` rows in `activity_log`, `0` in `activity_events`) and `vora_e2e.db` after running Tests 1–3 (`0` rows in `activity_events`).
  3. **API-to-UI Schema Mismatch (`GET /api/activities` vs `Activity.tsx:55-73`):**
     - `GET /api/activities` returns `{id, event_type, title, detail, status, metadata, created_at}` — it **omits** top-level `application`, `timestamp`, and `error` (burying `application` and `error` inside `metadata`).
     - As a result, `Activity.tsx:63` (`item.error ? ... : item.detail`) **never** appends the error detail string on the Activity screen!
     - `Activity.tsx:64-71` maps any status other than `failed`/`running`/`stopped` to `'success'` (`done`), causing `Intent: close_app` with `status="awaiting_approval"` to display a green **`done`** badge (observed verbatim in headless Edge `/#/activity` DOM dump: `13:21:08 Intent: close_app done close settings`).
     - `APPLICATION_SEARCH_STARTED` rows remain stuck with **`running`** badges forever in the timeline because each step appends a new row instead of updating a session.
  4. **Live UI Updates:**
     - `ws://127.0.0.1:8021/ws/system?interval=0.5` connected and streamed system metrics (`cpu_percent`, `active_window_title`, etc.), **not** activity or task events.
     - `Activity.tsx:49-89` fetches `activitiesApi.list(150)` and `memoryApi.search('', 'task_history')` **only once on mount** (`[backendMode, backendStatus]`), with no polling, no WebSocket, and no refresh button; `Overview.tsx:252` requires clicking a manual `Refresh` button.

### E2E Test 6 — Mouse & Keyboard Control + Physical Input Interruption + Emergency Stop
- **Status:** **PARTIALLY WORKING** (Low-level Win32 input & API emergency stop work; permission gate on `/api/vision/input`, physical interruption detection, and OS-global emergency stop hotkey are broken/missing)
- **Exact Requests & Observed Evidence (`:8021`):**
  1. **Control Mode Endpoints:**
     - `GET /api/control/status` -> `200`, `mode="USER_CONTROL"`, `emergency_stop=false`.
     - `POST /api/control/start` -> `200`, `mode="ASSISTANT_CONTROL"`.
     - `POST /api/control/pause` -> `200`, `mode="PAUSED"`.
     - `POST /api/control/stop` -> `200`, `mode="USER_CONTROL"`.
  2. **`CONFIRM` Permission Gate Bypass & `USER_CONTROL` Bypass on `/api/vision/input`:**
     - `POST /api/vision/input` with `{"action": "move", "x": -99999, "y": -99999}` -> **`HTTP 400`** (`"Coordinates (-99999, -99999) are outside screen bounds (0..1535, 0..863)."`), proving `input_control.move_mouse` executed without any confirmation check.
     - Safe zero-displacement probe at current cursor `(698, 753)` while `control_mode == "USER_CONTROL"`: `POST /api/vision/input` with `{"action": "move", "x": 698, "y": 753}` -> **`HTTP 200`** (`{"ok": true, "action": "move_mouse", "x": 698, "y": 753}`). `main.py:835` calls `_run_guarded(action_id, params)` without `require_confirm=True` and never checks `app.state.control_mode`.
     - `InputActionRequest` (`models.py:268-289`) lacks a `button` field and `main.py:834` strips `button` from `params`, preventing custom button selection on `click`/`drag`.
  3. **Chat-Triggered Input Action Approval Gate:**
     - `POST /api/chat` with `{"message": "move mouse 100 100", "execute": true}` -> **`HTTP 200`**, `task.status="awaiting_approval"`, `reply="Approval required: Mouse move"`.
  4. **Emergency Stop Enforcement & Reset:**
     - `POST /api/emergency-stop` (`{"reset": false}`) -> **`HTTP 200`**, `{"emergency_stop": true, "cancelled_tasks": 1, "message": "Emergency stop active. Cancelled 1 task(s)."}` (cancelled the awaiting `mouse_op` task).
     - `POST /api/vision/input` (`{"action": "move", "x": 698, "y": 753}`) while stopped -> **`HTTP 423`** (`{"detail": "Execution blocked: Emergency stop is active."}`).
     - `POST /api/chat` (`{"message": "Open Notepad"}`) while stopped -> **`HTTP 200`**, `task=null`, `reply="Cannot submit task while emergency stop is active."`.
     - `POST /api/emergency-stop` (`{"reset": true}`) -> **`HTTP 200`**, `{"emergency_stop": false, "cancelled_tasks": 0}`.
  5. **Physical Input Interruption:** **NOT IMPLEMENTED.** Repo scan confirmed zero occurrences of `GetLastInputInfo`, `SetWindowsHookEx`, `WH_MOUSE`, or `WH_KEYBOARD`. If the user physically moves the mouse or types during an automation loop (`type_text`, `drag`, multi-step tasks), VORA does not pause or yield control.
  6. **Global Emergency Stop Hotkey (`Ctrl+Shift+X`):** **FRONTEND-WINDOW ONLY (NOT OS-GLOBAL).** Implemented in `frontend/src/App.tsx:75-82` via `window.addEventListener('keydown', ...)`. No backend/Windows global hotkey (`RegisterHotKey`) exists, so pressing `Ctrl+Shift+X` while Notepad or another app is focused does **not** halt VORA. *(Interactive browser keypress was not executed in headless Edge; verified via source inspection.)*
  7. **DPI Coordinate Scaling Mismatch:** **VERIFIED.** `input_control.get_screen_bounds()` returned `(0, 0, 1535, 863)` while `desktop_vision.capture_screenshot()` returned `1920x1080` (`pillow`). Any vision-to-mouse coordinate passed from screenshot pixels >1535 or >863 fails validation, and lower coordinates hit wrong screen positions (1.25× offset).

---

## 5. Classified Windows Integration Bugs & Bottlenecks

### Critical

1. **`/api/vision/input` Bypasses `CONFIRM` Permission Gate and `control_mode`**
   - **Location:** `backend/app/main.py:826-835` (`vision_input`), `backend/app/models.py:268-289` (`InputActionRequest`)
   - **Evidence:** `vision_input` calls `_run_guarded(action_id, params)` with default `require_confirm=False`, and never checks `app.state.control_mode`. Live probe `POST /api/vision/input {"action": "move", "x": 698, "y": 753}` returned `HTTP 200` while `control_mode == "USER_CONTROL"`.
   - **Impact:** Any client calling `/api/vision/input` can move/click the mouse or type/send arbitrary shortcuts (`type_text`, `press_shortcut`) with zero user approval even when assistant control is off.
   - **Recommended Fix:** Require explicit confirmation (`require_confirm=True` + `confirm` flag in `InputActionRequest`) or an active `ASSISTANT_CONTROL` session token, and reject input when `control_mode != "ASSISTANT_CONTROL"`.
   - **Dependencies:** `backend/app/models.py`, `backend/app/main.py`, frontend callers of `visionApi.input`.

2. **Physical User Input Interruption & OS-Global Emergency Stop Hotkey Not Implemented**
   - **Location:** `backend/engines/input_control.py:114-122`, `frontend/src/App.tsx:75-82`
   - **Evidence:** Full scan of `backend/` found zero references to `GetLastInputInfo`, `SetWindowsHookEx`, `WH_MOUSE`, `WH_KEYBOARD`, or `RegisterHotKey`. `Ctrl+Shift+X` only listens on the browser `window` (`App.tsx:116`).
   - **Impact:** When VORA automates another Windows app (which holds foreground focus), `Ctrl+Shift+X` cannot stop VORA, and physical user mouse/keyboard activity does not interrupt VORA's `SendInput`/`SetCursorPos` stream.
   - **Recommended Fix:** Register a Windows global hotkey (`RegisterHotKey` on a dedicated Win32 message thread or Tauri global shortcut) for `Ctrl+Shift+X` calling `orchestrator.emergency_stop_all()`, and poll `GetLastInputInfo` / cursor-delta checks before/during input actions to auto-pause on physical user input.
   - **Dependencies:** `backend/app/orchestrator.py`, `backend/app/security.py`, `backend/engines/input_control.py`.

### High

3. **Duplicate `record_activity` / `list_activities` Definitions in `db.py` Break Activity Schema & UI**
   - **Location:** `backend/app/db.py:336-371` (dead definitions for `activity_events`) vs `backend/app/db.py:528-589` (active overrides for `activity_log`); `frontend/src/screens/Activity.tsx:55-73`
   - **Evidence:** Live SQLite inspection showed `activity_events` has `0 rows` in both `vora.db` and `vora_e2e.db`, while `activity_log` has `37` rows. `GET /api/activities` omits top-level `application`, `timestamp`, and `error`, causing `Activity.tsx:63` to drop error messages and `Activity.tsx:64-71` to render `awaiting_approval` as `"done"` (observed in `/#/activity` DOM dump).
   - **Impact:** `activity_events` table is completely dead; error strings are hidden in Activity UI; pending approval events falsely display `done`; `APPLICATION_SEARCH_STARTED` rows stay `running` permanently; no `/api/activity` or `/api/activity/summary` or live WS updates exist.
   - **Recommended Fix:** Consolidate into one canonical activity table/session model, remove the shadowed methods in `db.py`, expose top-level `application`, `task_id`, `error`, and `timestamp` in `/api/activities`, map statuses accurately in `Activity.tsx`, and push activity updates over WebSocket or event stream.
   - **Dependencies:** `backend/app/db.py`, `backend/app/main.py`, `frontend/src/screens/Activity.tsx`, `frontend/src/lib/api.ts`.

4. **DPI Scaling Mismatch Between `input_control` and `desktop_vision`**
   - **Location:** `backend/engines/input_control.py:125-136` (`get_screen_bounds`), `backend/engines/desktop_vision.py:65-98` (`capture_screenshot`)
   - **Evidence:** On 125% Windows scaling, `input_control.get_screen_bounds()` returned `(0, 0, 1535, 863)` while `capture_screenshot()` returned `1920x1080` (`physical_desktop_res = [1920, 1080]`).
   - **Impact:** Any click/move coordinate derived from a screenshot (`>1535` or `>863`) is rejected with `ValueError`, and smaller coordinates miss their target by 25%.
   - **Recommended Fix:** Either call `SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2)` before `GetSystemMetrics`/`SetCursorPos`, or normalize/scale coordinates explicitly between physical screenshot pixels and logical virtual screen coordinates.
   - **Dependencies:** `backend/engines/input_control.py`, `backend/engines/desktop_vision.py`.

5. **Windows 11 Stub Apps & Multi-Window `ApplicationFrameHost.exe` Break Verification & Closing**
   - **Location:** `backend/engines/app_control.py:99-121` (`_get_window_titles_by_pid`), `469-553` (`_verify_launch`), `614-677` (`close_application`), `backend/app/orchestrator.py:132-136`
   - **Evidence:**
     - `POST /api/applications/launch {"app_name": "calculator"}` launched `calc.exe` (`PID 24888`), exited, spawned `CalculatorApp.exe` (`PID 22964`) inside `ApplicationFrameHost.exe` (`PID 20608`); subsequent `POST /api/apps/close {"app_name": "calculator"}` failed with **`HTTP 400`** (`"No running application found matching: calculator"`).
     - `EnumWindows` probe showed `ApplicationFrameHost.exe` `PID 20608` owned **both** `"Calculator"` (`hwnd 1379768`) and `"Settings"` (`hwnd 134426`), while `_get_window_titles_by_pid()` stored only `{20608: "Calculator"}`.
     - `vora.db` `task-a4d238d0da` (`open setting`) logged `verified=False` (`unconfirmed_after_timeout`), yet `TaskOrchestrator` marked the task `status="completed"`, `progress=100`.
   - **Impact:** Users cannot close UWP/stub apps (`calculator`, `settings`, `camera`) via VORA; background UWP launches under `ApplicationFrameHost.exe` fail window detection; unconfirmed launches report false task completion.
   - **Recommended Fix:** Track windows by `(hwnd, pid, title)` instead of `pid -> str`; inspect `ApplicationFrameWindow` child processes/titles; add `CalculatorApp.exe` / `SystemSettings.exe` / UWP window-close (`WM_CLOSE` via `hwnd`) support to `close_application`; fail or mark `unconfirmed` in `orchestrator` when `res.get("verified") is False`.
   - **Dependencies:** `backend/engines/app_control.py`, `backend/app/orchestrator.py`, `backend/app/main.py`.

6. **`explorer.exe` Not Protected in `PROTECTED_SYSTEM_PROCESSES` Despite Being in `KNOWN_APP_ALIASES`**
   - **Location:** `backend/engines/app_control.py:19-33, 41, 624-638`
   - **Evidence:** `KNOWN_APP_ALIASES["explorer"] = ["explorer.exe"]`, while `PROTECTED_SYSTEM_PROCESSES` omits `"explorer.exe"`.
   - **Impact:** Saying `"close explorer"` and approving will execute `taskkill /IM explorer.exe`, terminating the Windows desktop shell/taskbar.
   - **Recommended Fix:** Guard `explorer.exe` in `close_application` (close specific Explorer folder windows via Shell/HWND `WM_CLOSE`, never `taskkill /IM explorer.exe`).
   - **Dependencies:** `backend/engines/app_control.py`.

### Medium

7. **Incomplete App Discovery & Unresolved `.lnk` Shortcuts**
   - **Location:** `backend/engines/app_control.py:170-204, 288-354`
   - **Evidence:** `33` of `40` Registry `Uninstall` DisplayNames were not matched; `3` Start Menu `.url` files were skipped; `9` of `64` Start Menu `.lnk` shortcuts were dropped by `display_name.lower()` deduplication; `.lnk` targets/icons are never resolved.
   - **Recommended Fix:** Index Registry `Uninstall` keys (`DisplayName`, `DisplayIcon`, `InstallLocation`), resolve `.lnk` targets via `win32com.client` (`WScript.Shell`), include `.url` shortcuts, and deduplicate by `(application_type, launch_identifier)` instead of display name alone.

8. **Apps Screen (`Apps.tsx`) Reports `0% CPU`, Substring-Matches Running Processes, and Lacks Search Filter**
   - **Location:** `frontend/src/screens/Apps.tsx:55-82, 152-163`, `backend/engines/app_control.py:141-151`
   - **Evidence:** Live `/#/apps` DOM showed `0% CPU` on all running cards (`Antigravity`, `brave`, `ChatGPT`, `Cmd`, `Code`), duplicate `Calc` + `Calculator` cards, and `Apps.tsx:68` matches `r.name.includes(key)` by substring.
   - **Recommended Fix:** Return per-process CPU % from `list_running_apps()`, match running state via exact executable basename/launch identifier, and add a search filter input separate from quick-launch.

9. **`POST /api/vision/input` Drops `button` Parameter and `main.py` Maps `FileNotFoundError` to `400`**
   - **Location:** `backend/app/main.py:637-638, 834`, `backend/app/models.py:268-289`
   - **Evidence:** `POST /api/applications/launch {"app_name": "NonExistentVoraApp12345"}` returned `HTTP 400` instead of `404`; `main.py:834` strips `button` before calling `_handle_mouse_op`.
   - **Recommended Fix:** Map `FileNotFoundError` to `404` and `PermissionError` (`WinError 740`) to `403`/`423` with explicit UAC guidance; add `button` to `InputActionRequest` and preserve it in `vision_input`.

### Low

10. **NLU Compound Command Fallback Bug (`"open camera and take a photo"` -> Single `open_app`)**
    - **Location:** `backend/app/nlu.py:117-144, 482-504`
    - **Evidence:** Observed in `vora.db` `task-a411b5deea`: `_try_multi_step` split on `" and "`, failed to classify `"take a photo"` deterministically, and fell back to `open_app(app_name="camera and take a photo")`.
    - **Recommended Fix:** Prevent `open_app` regex from swallowing compound `"and"` clauses when the first clause already matches an action, or route unresolved multi-clause commands to AI fallback / clarification.

11. **Stale Pre-Existing Backend Process (`PID 5876` on `:8000`)**
    - **Location:** Live runtime `PID 5876` vs `backend/app/main.py` & `backend/engines/system_monitor.py`
    - **Evidence:** `PID 5876` started `18:45:42` before edits at `18:48:48`/`18:51:06`, causing `/api/system/metrics` and `/ws/system` to return `404` on `:8000` and `:3000/api/system/metrics`.
    - **Recommended Fix:** Restart the backend process cleanly after code changes (and avoid hardcoded `DEFAULT_DB_PATH` by supporting `VORA_DB_PATH` env var for isolated runs).
