# VORA System Monitoring & Performance Audit

**Auditor:** Agent 5 — System Monitoring and Performance Auditor  
**Audit Date:** 2026-12-18 (Measurement window: `2026-12-18T13:32:13Z` – `13:38:00Z` / `19:02:56` – `19:08:00+05:30`)  
**Repository:** `c:\Users\Deviprasad\Desktop\projects\VORA`  
**Scope:** R3 (System Monitoring, Polling/Background Loops, Resource Consumption, Bottleneck Classification) and **E2E Test 4** (System Monitoring vs Independent Windows Measurement).  
**Constraint Compliance:** Zero modifications to `backend/`, `frontend/`, or `README.md`; zero packages installed; no existing VORA processes terminated.

---

## 1. Executive Summary

VORA's on-demand system monitoring engine (`backend/engines/system_monitor.py`) is genuinely lightweight when isolated (`5.82 ms` warm latency, `0.00%` idle CPU, `~55.8–56.2 MB` RSS for the Python backend), and its RAM, disk, battery, cumulative network byte counters, and Win32 foreground-window detection match independent Windows OS telemetry accurately.

However, empirical inspection and live runtime testing uncovered **one critical operational mismatch**, **two high-severity performance/correctness defects**, and **several medium/low bottlenecks**:

1. **CRITICAL (Live Runtime State):** The running backend process (`uvicorn`, PID `5876`, started `18:45:42` without `--reload`) predates the edits to `backend/app/main.py` (`18:48:48`) and `backend/engines/system_monitor.py` (`18:51:06`). Consequently, live requests to `GET /api/system/metrics` return **`404 Not Found`** and `WS /ws/system` is rejected with **`HTTP 403`**, while Vite (`PID 10428`) serves updated frontend code that actively requests both endpoints.
2. **HIGH (`/api/health` 2-second synchronous stall):** `GET /api/health` takes **`2013–2103 ms`** per request whenever Ollama is not running because `local_ai.is_available()` executes a synchronous `requests.get("http://127.0.0.1:11434/api/tags", timeout=2.0)` that blocks for the full `2004.06 ms` Windows TCP connect timeout on every health check.
3. **HIGH (Efficiency Profile Bypass, Duplicate Telemetry Paths & Shared State Corruption):**
   - `AppContext.tsx` unconditionally opens `ws://.../ws/system?interval=1.5` whenever `backendStatus === 'connected'`, **even when `perfMode === 'efficiency'`** (violating the UI's "zero background cost / static read-outs" guarantee).
   - When `System.tsx` live polling (`1s` or `5s`) is enabled, it runs a **second** `setInterval` polling `GET /api/system/metrics` concurrently with `AppContext`'s `1.5s` WebSocket stream, while `System.tsx`'s `useMemo` immediately shadows its own HTTP state with `liveMetrics` from the WebSocket.
   - Because `system_monitor.py` uses a single global `_net_prev` dictionary and `psutil.cpu_percent(interval=None)` uses `psutil`'s global CPU timer, concurrent callers (`/ws/system` + `/api/system/metrics` + `/api/health`) corrupt each other's sampling windows (producing `0.0%` cold/back-to-back CPU readings and skewed network deltas).
4. **MEDIUM (`8x` Network Unit Conversion Error & Placeholder UI Telemetry):** The backend computes `net_upload_kbps` / `net_download_kbps` in **KiB/s (KB/s)** (`bytes / 1024 / s`), whereas `AppContext.tsx`, `System.tsx`, and `Overview.tsx` divide by `1000` (yielding MB/s) and label the value **`Mbps`** — under-reporting network throughput in Mbps by **~8x**. Several UI panels (`TOP_PROCESSES`, per-core loads, multi-volume storage, temperature `0°C` + static bar chart, `Session CPU time 0:04`, battery auto-efficiency notice) remain unpopulated or hardcoded.

---

## 2. Environment & Measurement Methodology

### 2.1 Host Hardware & Software Environment

Captured via `Get-CimInstance Win32_OperatingSystem`, `Win32_Processor`, `Win32_ComputerSystem`, `Win32_Battery`, `python --version`, and `node --version` at `2026-12-18T19:02:56+05:30`:

| Component | Measured Value |
|---|---|
| **OS** | Microsoft Windows 11 Home Single Language `10.0.26300` (Build `26300`) |
| **CPU** | AMD Ryzen 5 5600H with Radeon Graphics — **6 physical cores / 12 logical processors** |
| **Total Physical RAM** | `16,472,600,576` bytes (**15.34 GiB**) |
| **Battery** | Present (`1` unit via `Win32_Battery`, AC connected / charging at `93–94%`) |
| **Python Runtime** | `Python 3.12.10` (`psutil 7.2.2`, `httpx 0.28.1`, `websockets 17.4`) |
| **Node Runtime** | `Node v26.15.0` (Vite `6.0.7`, React `18.3.1`, TypeScript `5.7.2`) |
| **Desktop Shell** | None (`src-tauri/` is absent; running as FastAPI + Vite React web stack despite `Settings.tsx:522` mentioning `Tauri 2 + Rust`) |

### 2.2 Live Running VORA Processes Discovered

| Role | PID | Parent PID | Start Time (`+05:30`) | Listening Port / Socket State | Command Line |
|---|---:|---:|---|---|---|
| **Backend (`uvicorn`)** | `5876` | `19364` | `2026-12-18T18:45:42` | `127.0.0.1:8000` (`Listen`, 0 established peers) | `"...\Python312\python.exe" -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000` |
| **Frontend (`vite`)** | `10428` | `28740` | `2026-12-18T18:11:29` | `0.0.0.0:3000` (`Listen`), `127.0.0.1:3000` (2 established idle peers: `54673`, `58887`) | `"node" "...\vite\bin\vite.js" --host 0.0.0.0 --port 3000 --strictPort` |
| **Frontend (`esbuild`)** | `27360` | `10428` | — | Child of Vite | `...\esbuild.exe --service=0.25.12 --ping` |
| **Dev Wrapper (`npm`)** | `17468` | `1888` | — | Parent of `cmd.exe` | `"...\node.exe" "...\npm-cli.js" run dev` |
| **Dev Wrapper (`cmd`)** | `28740` | `17468` | — | Parent of Vite | `cmd.exe /d /s /c vite --host 0.0.0.0 --port 3000 --strictPort` |

> **Important Timestamp Mismatch Verified:** `backend/app/main.py` (`18:48:48`), `backend/engines/system_monitor.py` (`18:51:06`), `frontend/src/state/AppContext.tsx` (`18:49:28`), and `frontend/src/screens/System.tsx` (`18:49:42`) were all modified **after** `uvicorn` PID `5876` started at `18:45:42` without `--reload`. Because we were instructed not to terminate running user/VORA processes, we measured **both**:
> 1. **Live running instances** (`PID 5876` on `:8000`, `PID 10428` on `:3000`), and
> 2. **Current on-disk repository code** (`create_app(db_path=<scratch_db>)` launched in an isolated ephemeral subprocess on `127.0.0.1:8019`, `PID 21736`, cleanly terminated after measurement so `backend/vora.db` and running processes were untouched).

### 2.3 Measurement Methods

- **Process CPU & Memory Sampling:** Python `psutil.Process(pid)` primed once before each window and sampled every `1.0s` (`cpu_percent(interval=None)`, `memory_info().rss`, `memory_full_info().private`, `memory_full_info().uss`, `num_threads()`, `num_handles()`). Note that `psutil` reports `cpu_raw_pct` relative to a single logical core (`0–1200%`); both `cpu_raw_pct` and system-normalized `cpu_sys_pct = cpu_raw_pct / 12` are reported.
- **Endpoint & WebSocket Latency:** Timed via `time.perf_counter()` using `httpx.Client` / `httpx.AsyncClient` and `websockets` (`17.4`).
- **Independent Windows Ground Truth (E2E Test 4):**
  - CPU: `Get-CimInstance Win32_Processor` (`LoadPercentage`) and `Get-Counter '\Processor(_Total)\% Processor Time'`
  - RAM: `Get-CimInstance Win32_OperatingSystem` (`TotalVisibleMemorySize`, `FreePhysicalMemory`)
  - Disk: `Get-CimInstance Win32_LogicalDisk -Filter "DeviceID='C:'"` (`Size`, `FreeSpace`)
  - Network: `Get-NetAdapter | Where-Object Status -eq 'Up' | Get-NetAdapterStatistics` across a `1.563s` delta window
  - Battery: `Get-CimInstance Win32_Battery` (`EstimatedChargeRemaining`, `BatteryStatus`)
  - Active Window: Direct Win32 `ctypes.windll.user32` (`GetForegroundWindow`, `GetWindowTextW`, `GetWindowThreadProcessId`) + `psutil.Process(pid).name()`

---

## 3. Code Inspection Findings

### 3.1 Backend (`backend/engines/system_monitor.py` & `backend/app/main.py`)

1. **`backend/engines/system_monitor.py`:**
   - **No background threads / no blocking `cpu_percent(interval=...)`:** `get_system_metrics(disk_ttl_seconds=5.0)` (`lines 87–150`) is purely on-demand and calls `psutil.cpu_percent(interval=None)` (`line 95`).
   - **Disk TTL Cache (`_get_disk_metrics`, `lines 24–45`):** Correctly caches `psutil.disk_usage(root)` for `disk_ttl_seconds` (default `5.0s`) under `_lock`. However, it only inspects the drive of `os.getcwd()` (`lines 37–38`), ignoring other mounted volumes.
   - **Shared Global `_net_prev` State (`lines 17, 48–74`):** `_get_network_metrics()` stores one module-level `{"timestamp", "bytes_sent", "bytes_recv"}` baseline. Multiple concurrent consumers (e.g., `/ws/system` + `/api/system/metrics` or two browser tabs) overwrite each other's baseline, producing sub-second `elapsed` intervals and erratic throughput readings.
   - **Global `psutil.cpu_percent(interval=None)` State (`line 95` & `main.py:416`):** `psutil.cpu_percent(interval=None)` shares a single global last-sample timestamp across the entire process. Calling `/api/health` or `/api/system/metrics` concurrently with `/ws/system` resets the interval for the next caller (observed directly as `cpu_percent: 0.0` on WS tick 1 after `/api/health`).
   - **Network Unit Naming vs Calculation (`lines 72–73`):** Computes `(bytes_delta / 1024.0) / elapsed` — i.e., **KiB/s (KB/s)** — in fields named `net_upload_kbps` / `net_download_kbps` (confirmed by `backend/tests/test_phase2_system_monitor.py:76`: `# +2048 bytes sent, +4096 bytes recv over 2.0s => 1.0 KB/s up, 2.0 KB/s down`).

2. **`backend/app/main.py`:**
   - **`health()` (`lines 385–429`):** Synchronous `def` route calling:
     - `ai.is_available(settings.local_ai_url)` (`line 399`) when `settings.local_ai_enabled` is `True` (default `True` in `models.py:200`) → executes synchronous `requests.get("http://127.0.0.1:11434/api/tags", timeout=2.0)` (`local_ai.py:63`), stalling every `/api/health` call for **~2.0 seconds** when Ollama is offline.
     - `ve.get_voice_status()` (`line 407`) → calls `_list_microphones()` (`voice_engine.py:73–105`) on every health poll (`22.75 ms`).
     - `psutil.disk_usage("/")` (`line 388`) → bypasses `system_monitor._get_disk_metrics()` TTL cache and uses `/` instead of explicit system drive.
   - **`ws_system()` (`lines 765–781`):** `async def` WebSocket handler running an independent `while True` loop per connected client (`clamped = max(0.5, min(10.0, float(interval)))`, calling `await asyncio.to_thread(sm.get_system_metrics)` + `await asyncio.sleep(clamped)`). Multiple clients duplicate work and race on `_net_prev` / `cpu_percent`.
   - **`apps_running()` (`lines 704–710`):** Calls `app_control.list_running_apps()`, which iterates `psutil.process_iter(["pid", "name", "exe", "memory_info", "status"])` (`~933.9 ms` uncached).
   - **`applications_list()` / `apps_installed()` (`lines 677–731`):** Calls `app_control.discover_installed_applications()`, which spawns a synchronous `powershell -Command "Get-StartApps ..."` (`timeout=6s`) and walks Start Menu directories on cold call (`~747.2 ms`), cached for `60s` (`_DISCOVERY_TTL_SECONDS`). Note `applications_list()` also writes all rows into SQLite (`db.sync_discovered_apps(apps)`) on every request (even cache hits!).
   - **`_handle_open_app()` (`lines 72–150`) & `apps_open()` (`lines 733–737`):** `_handle_open_app` reloads and JSON-parses all `db.list_apps()` rows on every launch, and `app_control._verify_launch` (`app_control.py:489–530`) blocks in a `time.sleep(0.25)` polling loop for up to `2.5s` (`5.0s` UWP), re-iterating `psutil.process_iter` and `EnumWindows` every 250 ms. `/api/apps/open` also records a duplicate `"app_launch"` activity row (`line 736`) on top of `_handle_open_app`'s `APPLICATION_*` rows.

### 3.2 Frontend (`AppContext.tsx`, `System.tsx`, `Overview.tsx`, `Activity.tsx`, `Settings.tsx`, `Explain.tsx`, `Exports.tsx`)

1. **`frontend/src/state/AppContext.tsx`:**
   - **Efficiency Mode Bypass (`lines 352–383`):** Opens `new WebSocket(getSystemWsUrl(1.5))` unconditionally whenever `backendStatus === 'connected'` and `backendMode !== 'mock'`. It **does not check `perfMode`**, so `'efficiency'` mode still maintains an open WebSocket receiving and parsing JSON + updating React state every `1.5s`.
   - **Missing Auto-Reconnect (`lines 370–375`):** Only `ws.onerror` is wired (which calls `refreshSystemMetrics()` once); `ws.onclose` is not handled, so any backend restart or transient disconnect permanently stops live updates until `checkBackendHealth()` is manually triggered.
   - **High-Frequency Context Re-render Blast Radius (`lines 224–240, 533–600`):** Every `1.5s` WS tick calls `setLiveMetrics` and `setMetricsHistory` (allocating 4 new 60-element arrays). Because `liveMetrics` and `metricsHistory` are in `value`'s `useMemo` dependency array (`line 597`), the entire `AppContext` `value` reference changes every `1.5s`, forcing all `useApp()` consumers (`TopBar`, `Sidebar`, `HaltedBanner`, active screen) to re-render continuously even when not displaying live metrics.
   - **`perfMode` vs `backendSettings.performance_mode` Desync (`lines 118, 214–222`):** `perfMode` initializes to `'efficiency'` locally, whereas `backend/app/models.py:199` defaults `performance_mode` to `'balanced'`. `refreshSettings()` fetches `backendSettings` but never syncs `backendSettings.performance_mode` into `perfMode`.
   - **Timer Cleanup Leak (`lines 152, 162–165`):** `timers.current.push(timer)` accumulates every toast timeout ID without pruning completed IDs or clearing on unmount.

2. **`frontend/src/screens/System.tsx`:**
   - **Duplicate Polling & Shadowed State (`lines 39–113`):** When `perfMode !== 'efficiency'` and `live` is `'1s'` or `'5s'`, `System.tsx` starts a `setInterval` polling `GET /api/system/metrics` while `AppContext.tsx` is already streaming `/ws/system?interval=1.5`. Worse, `snap = useMemo(...)` (`lines 95–113`) replaces `polledSnap` with `liveMetrics` whenever `liveMetrics` is non-null, making `System.tsx`'s HTTP polling loop redundant and ineffective whenever the WebSocket is active.
   - **8x Network Unit Conversion Error (`lines 59–60, 106–107, 274, 278`):** Backend sends `KB/s` (`net_download_kbps`, `net_upload_kbps`); frontend divides by `1000` (yielding MB/s) and labels it **`Mbps`** (`AppContext.tsx:229-230`, `System.tsx:59-60`, `Overview.tsx:101-102`).
   - **Static / Unwired UI Elements:**
     - `TOP_PROCESSES = []` (`line 16`) — never wired to `/api/apps/running`.
     - `cores: []` (`mock.ts:64`) — shows `"No core telemetry available"`.
     - `storageVolumes: []` (`mock.ts:70`) — shows `"No storage volumes reported"`.
     - `temperatureC: 0` (`mock.ts:77`) — always renders `0°C` and static bar heights `[3, 5, 8, 12, 16, 14, 10, 6]` (`line 324`).
     - `"Session CPU time 0:04"` (`line 341`) — hardcoded literal.
     - `"12-hour trend"` (`line 220`) — mislabels a 60-sample (~90s) ring buffer.
     - `"Efficiency profile auto-activates below 20% battery."` (`line 308`) — unimplemented claim.

3. **Other Screens (`Overview.tsx`, `Activity.tsx`, `Explain.tsx`, `Exports.tsx`, `Settings.tsx`):**
   - `Overview.tsx`: Displays `liveMetrics` / `systemStatus` accurately (except network `Mbps` 8x unit bug at `lines 101–102, 388–389` and hardcoded `temperatureC` `0°C` at `line 411`, `"Good evening"` at `line 115`, `"0 h this month"` at `line 415`). No polling loops.
   - `Activity.tsx`: Fetches `activitiesApi.list(150)` and `memoryApi.search('', 'task_history')` once on mount/connection (`lines 49–89`); does not auto-poll or subscribe to live updates.
   - `Explain.tsx` (`lines 47–59`): Single `1000 ms` `setInterval` only while `playing === true`, cleanly cleared on unmount.
   - `Exports.tsx` (`lines 110–135`): Mock-mode progress uses a `120 ms` `setInterval` (`~3s` duration); does not clear the interval on component unmount if navigating away mid-mock-export.

---

## 4. Live Resource Consumption & Latency Benchmarks

### 4.1 Idle Baseline (12-Second Sampling Window, 1s Intervals)

Captured `2026-12-18T13:34:55Z` – `13:35:08Z` (`n = 12` samples per process, `12` logical cores):

| Process | PID | CPU% Avg (1-core / Sys) | CPU% Max (1-core / Sys) | RSS Avg (MB) | Private Avg (MB) | USS Avg (MB) | Threads | Handles |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **Live Backend (`uvicorn`, stale)** | `5876` | `0.00%` / `0.00%` | `0.00%` / `0.00%` | `56.17` | `57.46` | `35.21` | `3` | `536` |
| **Live Frontend (`vite`)** | `10428` | `0.00%` / `0.00%` | `0.00%` / `0.00%` | `79.20` | `192.40` | `37.22` | `14` | `334` |
| **Live Frontend (`esbuild`)** | `27360` | `0.00%` / `0.00%` | `0.00%` / `0.00%` | `18.23` | `32.40` | `8.65` | `45` | `341` |
| **Dev Launcher (`npm`)** | `17468` | `0.00%` / `0.00%` | `0.00%` / `0.00%` | `29.49` | `57.65` | `0.12` | `13` | `211` |
| **Dev Launcher (`cmd`)** | `28740` | `0.00%` / `0.00%` | `0.00%` / `0.00%` | `7.69` | `4.45` | `0.07` | `1` | `121` |
| **Core Stack Subtotal (Backend+Vite+esbuild)** | — | **`0.00%`** | **`0.00%`** | **`153.60 MB`** | **`282.26 MB`** | **`81.08 MB`** | `62` | `1,211` |
| **Full Dev Process Tree Total** | — | **`0.00%`** | **`0.00%`** | **`190.78 MB`** | **`344.36 MB`** | **`81.27 MB`** | `76` | `1,543` |
| *Fresh Backend (Current Disk Code, 6s idle)* | `21736` | `0.00%` / `0.00%` | `0.00%` / `0.00%` | `55.84` | `41.73` | `39.69` | `6` | `220` |

### 4.2 Active Workload Resource Consumption (10-Second Sampling Windows)

Two active read-only workloads were measured:
- **Workload A (Live Port 8000 via Vite `:3000` proxy):** Polling `/api/health` + `/api/system/active-window` sequentially every `1.0s` (`4` full cycles completed in `10s` due to `~2050 ms` `/api/health` latency).
- **Workload B (Current Disk Code on `:8019`, PID `21736`):** Simultaneous `WS /ws/system?interval=1.5` (`8` ticks received) + `GET /api/system/metrics` every `1.0s` (`10` HTTP requests), reproducing `AppContext.tsx` + `System.tsx` (`1s` mode) running concurrently.

| Workload & Process | PID | CPU% Avg (1-core / Sys) | CPU% Max (1-core / Sys) | RSS Avg (MB) | RSS Max (MB) | Private Avg (MB) | Threads Avg |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Workload A — Live Backend (`uvicorn`)** | `5876` | `0.15%` / `0.01%` | `1.50%` / `0.12%` | `56.82` | `56.92` | `57.96` | `3.0` |
| **Workload A — Live Frontend (`vite`)** | `10428` | `0.12%` / `0.01%` | `1.20%` / `0.10%` | `75.44` | `79.28` | `179.91` | `14.0` |
| **Workload A — `esbuild` / `npm` / `cmd`** | `27360,17468,28740` | `0.00%` / `0.00%` | `0.00%` / `0.00%` | `55.46` | `55.47` | `94.51` | `59.0` |
| **Workload B — Fresh Backend (WS + 1s HTTP)** | `21736` | **`0.88%` / `0.07%`** | **`3.10%` / `0.26%`** | **`63.78`** | **`63.80`** | **`49.79`** | `8.2` |

**Observation:** Even under combined `1.5s` WebSocket push + `1.0s` HTTP polling, the backend's system-wide CPU impact stays under **`0.1%` avg (`0.26%` peak)** and RSS rises by `+7.94 MB` (`55.84 → 63.78 MB`) for threadpool/HTTP/WS buffers.

### 4.3 Measured Endpoint Latencies & Microbenchmarks

| Target & Endpoint | HTTP Status | Latency (ms) | Notes / Root Cause |
|---|---:|---:|---|
| Live `:8000` `GET /api/system/metrics` | **`404`** | `1.01` | Stale process `PID 5876` lacks route |
| Live `:8000` `WS /ws/system?interval=1.5` | **`403`** | — | `InvalidStatus: server rejected WebSocket connection: HTTP 403` |
| Live `:8000` `GET /api/health` (call 1 / call 2) | `200` | `2020.69` / `2013.02` | Blocked by `local_ai.is_available()` 2.0s connect timeout |
| Live `:3000` `GET /api/health` (via Vite proxy) | `200` | `2033.12` | Proxy overhead `~12–20 ms` |
| Live `:8000` `GET /api/system/active-window` | `200` | `1.38` | Fast Win32 `GetForegroundWindow` |
| Live `:8000` `GET /api/apps/running` | `200` | `933.88` | Full `psutil.process_iter` across `175` processes |
| Live `:8000` `GET /api/apps/installed` (cold / warm) | `200` | `747.23` / `1.43` | `137` apps; cold spawns PowerShell `Get-StartApps`, warm hits 60s TTL cache |
| Fresh `:8019` `GET /api/system/metrics` (cold / warm) | `200` | `24.22` / `10.06` (`8.66` min) | Warm uses 5s disk TTL cache |
| Fresh `:8019` `GET /api/health` (call 1 / call 2) | `200` | `2102.66` / `2019.62` | Same `2004.06 ms` Ollama timeout bottleneck |
| Direct `local_ai.is_available("http://127.0.0.1:11434")` | — | **`2004.06`** | `ConnectTimeoutError(... connect timeout=2.0)` |
| Direct `voice_engine.get_voice_status()` | — | `22.75` | `stt=False, tts=True, mics=0` |
| Direct `system_monitor.get_system_metrics()` (50 calls) | — | `12.95` cold / `5.82` avg | Disk TTL cache avoids repeated `disk_usage` |

---

## 5. E2E Test 4 — System Monitoring vs Independent Windows Measurements

### 5.1 Live Running Instance (`127.0.0.1:8000`, PID `5876`)

- **Result for `/api/system/metrics` & `/ws/system`:** **FAIL (`404 Not Found` / `HTTP 403`)** because PID `5876` is running pre-Phase-2 code from `18:45:42`.
- **Result for `/api/health` & `/api/system/active-window`:** `200 OK` — active window matched Win32 (`hwnd=199298`, `pid=11064`, `process_name=Antigravity.exe`), RAM/Disk/Battery matched, `/api/health` stalled `~2020 ms` per request.

### 5.2 Current Repository Code (`127.0.0.1:8019`, PID `21736`) vs Independent Windows Ground Truth

Captured during `2026-12-18T13:35:42Z` – `13:35:54Z` (`19:05:42` – `19:05:54+05:30`):

| Metric | VORA `/api/system/metrics` (HTTP) | VORA `/ws/system` (4 ticks @ `1.5s`) | Independent Windows Measurement | Discrepancy & Verdict |
|---|---|---|---|---|
| **CPU %** | `11.3%` (`1.5s` after prime) | Tick 1: **`0.0%`**, Tick 2: `3.9%`, Tick 3: `3.0%`, Tick 4: `3.9%` | `Win32_Processor.LoadPercentage`: **`8%`**; `Get-Counter % Processor Time`: **`1.71%`** | **Partial / Noisy:** WS tick 1 returned `0.0%` due to shared `psutil` global CPU timer reset by preceding `/api/health` call; ticks 2–4 (`3.0–3.9%`) track quiet-idle host load accurately. |
| **RAM Used / Total / %** | `8.78 / 15.34 GB` (`57.2%`, `6.56 GB` avail) | `8.77 → 8.75 / 15.34 GB` (`57.2% → 57.1%`) | `Win32_OperatingSystem`: `16,086,524 KB` (`15.34 GB`) total, `6,871,332 KB` (`6.55 GB`) free → **`8.79 GB` used (`57.28%`)** | **Exact match** (`±0.01 GB` / `0.1%`). |
| **Disk (`C:`) Used / Total / %** | `104.68 / 475.78 GB` (`22.0%`) | `104.68 / 475.78 GB` (`22.0%`) | `Win32_LogicalDisk (C:)`: `Size=510,860,980,224 B` (`475.78 GB`), `Free=398,465,253,376 B` → **`104.68 GB` used (`22.00%`)** | **Exact match** (single CWD drive only; other volumes not reported). |
| **Network Cumulative Bytes** | Sent `286,264,530` / Recv `2,019,256,513` | Tick 1 Sent `286,753,183` / Recv `2,019,273,838` | `Get-NetAdapterStatistics` (`Wi-Fi`, 80 ms before Tick 1): Sent **`286,753,129`** / Recv **`2,019,273,784`** | **Exact match** (within `54` bytes over `80 ms`). |
| **Network Rate (`up / down`)** | `442.28 / 12.0 KB/s` (during test setup burst) | Tick 1: `64.57 / 2.29`, Tick 2: `0.18 / 0.59`, Tick 3: `0.07 / 0.10`, Tick 4: `0.42 / 0.50` **`KB/s`** | `Get-NetAdapterStatistics` (`1.563s` window): **`0.26 KB/s up / 0.45 KB/s down`** | **Backend KB/s matches; UI Mbps is WRONG (8x off):** Ticks 2–4 match Windows (`0.07–0.42` vs `0.26` up; `0.10–0.59` vs `0.45` down), **but** frontend divides `KB/s` by `1000` and labels it `Mbps` (8x under-report). |
| **Battery** | `94.0%`, `charging: true` | `94.0%`, `charging: true` | `Win32_Battery`: `EstimatedChargeRemaining=93%`, `BatteryStatus=2` (AC charging) | **Match (`±1%`):** Expected `GetSystemPowerStatus` vs WMI `Win32_Battery` granularity difference. |
| **Active Window** | `Antigravity.exe`, `pid: 11064`, `"Vora Offline Desktop Agen..."` (`8.66 ms`) | `Antigravity.exe`, `pid: 11064`, `"Vora Offline Desktop Agen..."` | Win32 `GetForegroundWindow`: `hwnd=199298`, `pid=11064`, `Antigravity.exe`, `"Vora Offline Desktop Agen..."` | **Exact match** (`1.43 ms` on `/api/system/active-window`). |
| **WS Cadence** | — | Ticks 2–4 wait: `1516.92`, `1517.18`, `1515.52 ms` | Expected `1500 ms` + `~6–16 ms` collection overhead | **Accurate** (`+16 ms` jitter per tick). |

**E2E Test 4 Verdict:**
- **On currently running live backend (`PID 5876`):** **FAILED** (`404` on `/api/system/metrics`, `403` on `/ws/system`).
- **On current repository code (`PID 21736`):** **PARTIALLY WORKING** — backend RAM, disk, battery, cumulative network bytes, and active window match Windows accurately; CPU/network-rate suffer from shared global state races under concurrent callers; frontend mislabels `KB/s / 1000` as `Mbps` (8x error).

---

## 6. Classified Bottlenecks & Bugs

| ID | Severity | Title | File & Function / Lines | Evidence & Impact | Recommended Fix | Dependencies |
|---|---|---|---|---|---|---|
| **PERF-01** | **Critical** | Stale non-reloading backend process causes live `404`/`403` on system monitoring | Runtime process `PID 5876`; `backend/app/main.py` (`system_metrics`, `ws_system`) | `uvicorn` started `18:45:42` without `--reload` before `main.py` (`18:48:48`) & `system_monitor.py` (`18:51:06`) edits. Live `/api/system/metrics` returns `404`; `/ws/system` returns `403`. All live UI telemetry fails until backend restarts. | Restart backend process (`uvicorn ...` or add `--reload` for dev scripts) and add startup build/version check. | None |
| **PERF-02** | **High** | `/api/health` blocks for `~2020 ms` per call when Ollama is offline | `backend/app/main.py:385–429` (`health`); `backend/engines/local_ai.py:55–74` (`is_available`) | `local_ai.is_available()` runs synchronous `requests.get(..., timeout=2.0)` on every `/api/health` request (`2004.06 ms` measured). Stalls initial frontend connection (`AppContext.tsx:325`), ties up AnyIO worker threads, and slows health polling to `<0.5 req/s`. | Cache Ollama/voice availability with TTL (e.g., `15–30s`) or probe asynchronously/lazily outside `/api/health`; use short socket check (`0.2s`) or non-blocking async `httpx` with TTL cache. | None |
| **PERF-03** | **High** | `AppContext` bypasses Efficiency profile with unconditional `1.5s` WebSocket stream | `frontend/src/state/AppContext.tsx:352–383` (`useEffect` WS); `frontend/src/screens/System.tsx:37, 345` | `AppContext` opens `ws://.../ws/system?interval=1.5` regardless of `perfMode === 'efficiency'`. Violates Efficiency promise ("no periodic polling... zero background cost") and prevents idle CPU/wakeups from dropping to zero when UI is open. | Gate WebSocket connection on `perfMode !== 'efficiency'` (or only connect when `System`/`Overview` is active or `perfMode === 'enhanced'`/`'balanced'`), and close WS when switching to `'efficiency'`. | PERF-05, PERF-09 |
| **PERF-04** | **High** | Duplicate concurrent WS + HTTP polling in `System.tsx` & shared global state race in `system_monitor.py` | `frontend/src/screens/System.tsx:39–113`; `backend/engines/system_monitor.py:17, 48–74, 95`; `backend/app/main.py:416, 765–781` | `System.tsx` polls `GET /api/system/metrics` every `1s`/`5s` while `AppContext` streams `/ws/system` every `1.5s`, and `System.tsx:95` shadows `polledSnap` with `liveMetrics`. Simultaneously, global `_net_prev` and `psutil.cpu_percent(interval=None)` are corrupted across callers (observed `0.0%` CPU on WS tick 1). | Use a single telemetry source in frontend (`AppContext` WS cadence driven by `perfMode`/screen, or on-demand HTTP in `System.tsx`). On backend, maintain per-session/per-WS-client delta state and share one cached broadcast snapshot across WS clients. | PERF-03 |
| **PERF-05** | **Medium** | `8x` Network unit conversion error (`KB/s` displayed as `Mbps`) | `backend/engines/system_monitor.py:72–73`; `frontend/src/state/AppContext.tsx:229–230`; `System.tsx:59–60, 274, 278`; `Overview.tsx:101–102, 388–389` | Backend computes KiB/s (`delta / 1024 / elapsed`) in `net_*_kbps`; frontend divides by `1000` (giving MB/s) and labels **`Mbps`**, under-reporting Mbps by `~8x` (`1 KB/s ≈ 0.008192 Mbps`). | Rename/document backend fields clearly (`_kbps` = kilobits/s or `_kibs` = KiB/s) and convert accurately in frontend (`(bytes_or_kib * 8) / 1000` for Mbps, or label `MB/s` / `KB/s`). | None |
| **PERF-06** | **Medium** | WebSocket has no reconnect logic and error handler only polls once | `frontend/src/state/AppContext.tsx:352–383` | No `ws.onclose` backoff/reconnect handler; `ws.onerror` calls `refreshSystemMetrics()` once and leaves UI stale thereafter. | Add bounded exponential backoff reconnect on `onclose` (only when `perfMode !== 'efficiency'` and `backendStatus === 'connected'`). | PERF-03 |
| **PERF-07** | **Medium** | `/api/apps/running` (`933.9 ms`) and cold `/api/apps/installed` (`747.2 ms`) block worker threads; `open_app` sleeps synchronously up to `2.5–5s` | `backend/engines/app_control.py:124–156, 241–285, 469–553`; `backend/app/main.py:72–150, 677–731` | `list_running_apps` scans `175` processes synchronously (`933.9 ms`); cold `discover_installed_applications` spawns `powershell Get-StartApps` (`747.2 ms`) and `applications_list` writes SQLite on every hit; `_verify_launch` blocks threadpool up to `5s` in `time.sleep(0.25)` loops. | Add short TTL cache (`2–5s`) to `list_running_apps`, skip `db.sync_discovered_apps` on cache hits, cache `db.list_apps()` aliases, and make launch verification async or background-tasked. | None |
| **PERF-08** | **Medium** | `AppContext` `value` `useMemo` triggers app-wide re-renders every `1.5s` | `frontend/src/state/AppContext.tsx:533–600` | `liveMetrics` and `metricsHistory` are in `AppContext` `value` deps, causing every `useApp()` consumer (`Sidebar`, `TopBar`, etc.) to re-render every `1.5s`. | Split high-frequency telemetry (`liveMetrics`, `metricsHistory`, `activeWindow`) into a dedicated `TelemetryContext` so chrome/unrelated screens don't re-render every tick. | PERF-03 |
| **PERF-09** | **Medium** | `perfMode` desynced from `backendSettings.performance_mode` & battery auto-efficiency unimplemented | `frontend/src/state/AppContext.tsx:118, 214–222`; `backend/app/models.py:199`; `System.tsx:308` | Frontend defaults to `'efficiency'`, backend defaults to `'balanced'`; `refreshSettings()` never syncs `performance_mode` into `perfMode`. Battery `<20%` auto-switch claimed in `System.tsx:308` does not exist. | Hydrate `perfMode` from `backendSettings.performance_mode` (or align defaults) and implement battery `<20%` policy if intended (or remove misleading copy). | PERF-03 |
| **PERF-10** | **Medium** | Unwired / hardcoded System Monitor cards (`TOP_PROCESSES`, cores, volumes, temperature, CPU time) | `frontend/src/screens/System.tsx:16, 220, 304–305, 324–332, 341`; `Overview.tsx:411, 415`; `system_monitor.py:37–40` | `TOP_PROCESSES` is `[]`, per-core loads & multi-volume disks aren't collected, temperature is always `0°C` with static bars, `Session CPU time 0:04` is hardcoded, and `ramHistory` (~90s) is labeled `"12-hour trend"`. | Either wire `psutil.cpu_percent(percpu=True)`, `disk_partitions()`, and `/api/apps/running` top processes, or remove/hide placeholder cards & misleading labels. | PERF-07 |
| **PERF-11** | **Low** | `/api/health` uses `psutil.disk_usage("/")` instead of `system_monitor` & `AppContext`/`Exports` minor timer hygiene | `backend/app/main.py:388`; `AppContext.tsx:162–165`; `Exports.tsx:110–135` | `disk_usage("/")` depends on CWD drive and skips TTL cache; `AppContext` `timers` ref isn't pruned/cleared on unmount; `Exports` mock `setInterval` isn't cleared on unmount. | Reuse `system_monitor._get_disk_metrics()` in `/api/health` and clear intervals/timeouts in `useEffect` cleanups. | None |
