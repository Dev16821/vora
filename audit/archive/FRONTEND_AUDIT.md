# VORA Frontend Functional Audit (`frontend/src/`)

**Audit Scope:** R2 — Frontend Functional Audit  
**Auditor:** Agent 3 (Frontend Functional Auditor)  
**Repository:** `c:\Users\Deviprasad\Desktop\projects\VORA`  
**Methodology:** Static source-code inspection of all 35 files under `frontend/src/` (`main.tsx`, `App.tsx`, `styles/globals.css`, `lib/*`, `lib/api/*`, `state/AppContext.tsx`, `components/*`, and all 14 screen files covering 15 routes in `screens/`), cross-checked directly against `backend/app/main.py`, `backend/app/models.py`, `backend/app/db.py`, and `backend/engines/*`.  
**Verification Boundary:** No application source files were edited, no builds/tests were modified, and live runtime execution was not performed in this Wave 1 static audit (live runtime E2E verification is covered by Wave 2/3 Agents 4 and 6). Accordingly, genuinely wired code paths are classified as `IMPLEMENTED BUT UNTESTED`, `PARTIALLY WORKING`, or `BROKEN` rather than `VERIFIED`.

---

## 1. Executive Summary

The VORA frontend is a React 18 + TypeScript + Tailwind CSS v3 application (`frontend/package.json`) organized around a hash router (`frontend/src/lib/router.tsx`) and a central `AppProvider` (`frontend/src/state/AppContext.tsx`). While a real typed API client (`frontend/src/lib/api.ts`) and several genuine backend integrations exist (health probing, chat command execution, task approval/cancellation, emergency stop, control mode, installed/running app management, SQLite memory inspection, activity fetching, WebSocket system metrics, and PDF/TXT document generation), **the frontend remains a hybrid of partially wired screens and unimplemented prototype UI**.

Key systemic issues identified:
1. **Two Parallel API Layers (`lib/api.ts` vs `lib/api/endpoints.ts`)**: `lib/api/endpoints.ts` defines an entire OpenAI/RAG/ML API surface (`/capabilities`, `/v1/chat/completions`, `/v1/models`, `/v1/inference`, `/v1/pipelines`, `/v1/embeddings`, `/v1/documents`, `/v1/rag/query`, `/v1/metrics/*`) that **does not exist** in `backend/app/main.py`. `Chat.tsx` falls back to `api.chat.stream` (`/v1/chat/completions`) if `/api/chat` fails with a fallbackable error in `auto` mode.
2. **Broken API Contracts**:
   - `Files.tsx` (`filesApi.search`) reads `res.files ?? []`, whereas `POST /api/files/search` (`backend/app/main.py:641-644`) returns `{"results": res}`, rendering the File Manager table permanently empty even when connected.
   - `filesApi.remove` (`frontend/src/lib/api.ts:367-372`) sends a JSON body on `DELETE /api/files/delete`, whereas `backend/app/main.py:666-668` expects `path` and `confirm` as query parameters.
3. **Silent False-Success & Simulated Fallbacks**: Several screens (`Exports.tsx`, `Files.tsx`, `Apps.tsx`, `WebAutomation.tsx`) either fall back to simulated timers/state with `"Success"` toasts when offline/mocked, or ignore `{ ok: false, error: ... }` payloads returned with HTTP 200 by backend endpoints (`docs_generate`, `web_scrape`, `apps_close`), displaying false success notifications.
4. **Performance Profile Gating Bypassed by Unconditional WebSocket + Duplicate Polling**: `AppContext.tsx:352-383` opens `/ws/system?interval=1.5` unconditionally whenever `backendStatus === 'connected'`, ignoring `perfMode === 'efficiency'`. Furthermore, `AppContext.tsx:118` defaults `perfMode` to `'efficiency'` and never syncs it from `backendSettings.performance_mode` (`'balanced'` by default in `backend/app/models.py:199`). When `System.tsx` is open in `1s` or `5s` live mode, it runs an HTTP `setInterval` polling `GET /api/system/metrics` concurrently with the active `/ws/system` WebSocket.
5. **Completely Mocked / Disconnected Workspaces & Controls**: `Welcome.tsx`, `Library.tsx`, `Explain.tsx`, `Automations.tsx` (workflows/builder), `Security.tsx` (permissions & security log), `TopBar` notifications, and large portions of `Chat.tsx` (conversation history, persistence across turns, regenerate, attach, delete) and `Settings.tsx` (General, Appearance scale, Models, Permissions, Data clear/retention, About) are disconnected from the backend. Meanwhile, backend endpoints `GET /api/security/actions`, `POST /api/vision/screenshot`, `GET /api/vision/windows`, and `POST /api/vision/input` have **zero UI consumers**.

---

## 2. Entry, Routing, State & API Layer Audit

### 2.1 Entry & Routing (`main.tsx`, `App.tsx`, `lib/router.tsx`, `lib/focusSearch.ts`, `lib/types.ts`)
- **`frontend/src/main.tsx`**: Mounts `<App />` into `#root` and imports `./styles/globals.css`.
- **`frontend/src/lib/router.tsx`**: Minimal hash router (`parseHash`, `useRoute`). Defaults to `'welcome'` whenever `window.location.hash` is empty (`line 7`). Onboarding completion is never persisted, so every fresh launch lands on `Welcome.tsx`.
- **`frontend/src/App.tsx`**:
  - Lazy-loads 13 screen modules mapped to 14 keys in `SCREENS` (`learn` aliases `Chat`), with `Welcome` eagerly imported and `Overview` as unknown-route fallback (`line 127`).
  - Global keyboard shortcuts (`lines 69-118`): `Ctrl+Shift+X` calls `app.triggerEmergencyStop()` and navigates to `security`; `Ctrl+K` opens `CommandPalette`; `?` opens `ShortcutsOverlay`; `Ctrl+F` dispatches `vora:focus-search` (`lib/focusSearch.ts`).
  - **Bug (`App.tsx:88`)**: `Ctrl+Shift+.` calls `e.preventDefault()` and does nothing, despite `SHORTCUTS` (`overlays.tsx:58`) listing `"Toggle reasoning mode (optional)"`.
  - **Bug (`App.tsx:110-114` vs `Explain.tsx:91`)**: `Explain.tsx` advertises `<Kbd>Esc</Kbd> exit`, and `SHORTCUTS` (`overlays.tsx:48`) lists `"Close overlay / exit Explain mode"`, but `App.tsx`'s `Escape` handler only closes `paletteOpen`, `shortcutsOpen`, and `notifOpen` — it never exits `Explain` mode.
  - **Suspense fallback (`ScreenLoader`, `lines 48-57`)**: Provides skeleton loading UI during lazy chunk loading.

### 2.2 Dual API Layer & Mock Fallback (`lib/api.ts`, `lib/api/*`, `lib/mock.ts`)
- **Parallel API Layer (`frontend/src/lib/api/endpoints.ts`, `index.ts`, `types.ts`, `mockFallback.ts`)**:
  - `endpoints.ts` exports `api` (`healthApi`, `chatApi`, `modelsApi`, `inferenceApi`, `pipelinesApi`, `embeddingsApi`, `documentsApi`, `ragApi`, `metricsApi`).
  - Targets routes (`/capabilities`, `/v1/chat/completions`, `/v1/models`, `/v1/inference`, `/v1/pipelines`, `/v1/embeddings`, `/v1/documents`, `/v1/rag/query`, `/v1/metrics/system`, `/v1/metrics/inference`, `/v1/metrics/stream`) that **do not exist** in `backend/app/main.py`.
  - `withMockFallback` (`lib/api/mockFallback.ts:38-54`) intercepts network errors, timeouts, and 5xx responses when `backendMode === 'auto'` (the default in `lib/api/config.ts:69`) and returns neutral/zeroed stubs (`mockHealth`, `mockCapabilities`, `mockModels`, `mockDocuments`, `mockSystemMetrics` from `lib/mock.ts`, etc.), while `mockChatCompletion`, `streamMockChat`, `mockInference`, `mockPipelineRun`, and `mockEmbeddings` throw `BACKEND_NOT_CONNECTED`.
  - `healthApi.check`, `modelsApi`, `inferenceApi`, `pipelinesApi`, `embeddingsApi`, `documentsApi`, `ragApi`, and `metricsApi` are **dead code** — not imported by any screen or `AppContext.tsx`. Only `api.chat.stream` is referenced (`Chat.tsx:219`).
- **Active VORA API Client (`frontend/src/lib/api.ts`)**:
  - Re-exports `./api/index` (`line 7`) and uses `request` from `./api/client.ts` and `getApiBaseUrl` from `./api/config.ts`.
  - Defines `voraHealthApi`, `voraChatApi`, `tasksApi`, `emergencyApi`, `memoryApi`, `settingsApi`, `filesApi`, `appsApi`, `activitiesApi`, `visionApi`, `voiceApi`, `docsApi`, `webApi`, `controlApi`, `systemApi`, and `getSystemWsUrl`.
  - **Contract mismatches in `lib/api.ts`**:
    - `filesApi.search` (`line 332`) expects `{ files: ... }`, but `backend/app/main.py:644` returns `{"results": res}`.
    - `filesApi.remove` (`line 367-372`) sends `body: { path, confirm }` on `DELETE /files/delete`, but `backend/app/main.py:667` expects query params `?path=...&confirm=...`.
    - `ActivityEventRecord` (`lines 403-414`) declares top-level `application?`, `error?`, `timestamp?`, `task_id?`, whereas `db.list_activities()` (`backend/app/db.py:578-589`) places `application` and `error` inside `metadata`.
    - `ActiveWindowResponse` (`lines 229-235`) declares `process?` and `app_name?`, missing `process_name` returned by `desktop_vision.active_window()` (`backend/engines/desktop_vision.py:155`).
- **`frontend/src/lib/mock.ts`**:
  - All 18 exported mock datasets (`conversations`, `researchConversation`, `learningConversation`, `lessons`, `lectureMeta`, `lectureSections`, `exportJobs`, `systemSnapshot` [all zeros], `files`, `pendingFileChanges`, `apps`, `appGroups`, `workspaceProfiles`, `workflows`, `automationRuns`, `browserSteps`, `extractedRows`, `securityEvents`, `permissionRows`, `activityEvents`, `notifications`) have been cleared to empty arrays or zeroed objects. Any screen/widget still reading exclusively from `mock.ts` renders empty states or zeros.

### 2.3 Global State & Real-Time Architecture (`state/AppContext.tsx`)
- **Health Check (`checkBackendHealth`, `lines 312-343`)**: Calls `GET /api/health` (`voraHealthApi.get`). On failure in `'auto'` mode, sets `backendStatus` to `'mock'` (`line 341`); in `'live'` mode, sets `'error'`. On success, fires 6 parallel background fetches: `refreshTasks`, `refreshSettings`, `refreshControlStatus`, `refreshActiveWindow`, `refreshActivities`, `refreshVoiceStatus`.
- **Silent Error Swallowing (`lines 204-291`)**: `refreshTasks`, `refreshSettings`, `refreshSystemMetrics`, `refreshActiveWindow`, `refreshActivities`, `refreshControlStatus`, and `refreshVoiceStatus` all catch and silently ignore errors (`catch { // ignore }`). Only `updateBackendSettings`, `approveTask`, `cancelTask`, `triggerEmergencyStop`, `resumeFromEmergencyStop`, `startControl`, `pauseControl`, and `stopControl` surface errors via `toast()`.
- **Settings Sync Bug (`lines 118, 214-222`)**: `perfMode` initializes to `'efficiency'`, and `refreshSettings()` stores `backendSettings` without updating `perfMode` from `backendSettings.performance_mode` (which defaults to `'balanced'` in `backend/app/models.py:199`).
- **WebSocket Management (`lines 352-383`)**:
  - Connects to `getSystemWsUrl(1.5)` (`/ws/system?interval=1.5`) whenever `backendStatus === 'connected'` and `backendMode !== 'mock'`.
  - **No `perfMode` gating**: Keeps the 1.5s WebSocket stream running even when `perfMode === 'efficiency'`.
  - **No reconnect on `onclose`**: Only handles `ws.onerror` (single fallback HTTP poll), not `ws.onclose` if the backend restarts or drops the connection.
  - **No task polling**: `tasks` are only fetched at initial health check and after `emergency_stop` / `control_stop` (plus synchronous `Chat.tsx` responses). Long-running or externally triggered tasks never update automatically.

---

## 3. Shared Components Audit (`components/*`)

- **`frontend/src/components/layout.tsx`**:
  - `Sidebar`: Renders 13 nav items across 3 groups (`Omni-Scholar`, `Digital Concierge`, `General`), plus backend connection indicator (`Live` / `Mock` / `Checking` / `Error`). Note: `Sidebar` `New conversation` button (`line 144`) only navigates to `'chat'` — if already on `'chat'`, it does not reset an active conversation to `'new'`.
  - `TopBar`: Live status pills (`Online/Offline`, `Mic ready/Mic off`, `activeTask`, `controlMode`) read real `AppContext` state. `Stop` button (`line 324`) triggers real `triggerEmergencyStop()` and navigates to `'security'`.
  - `NotificationsPanel` (`lines 368-421`): Reads `notifications` from `../lib/mock` (`[]`). No backend API or live event feed populates notifications.
  - `HaltedBanner` (`lines 451-483`): Real integration with `resumeFromEmergencyStop()` and `checkBackendHealth()`.
  - `ToastHost` (`lines 424-448`): Functional local toast queue (max 3 visible, 4.2s auto-dismiss).
- **`frontend/src/components/overlays.tsx`**:
  - `CommandPalette`:
    - **Disconnected/False Feedback (`lines 113-122`)**: `"Organize my Downloads folder"` navigates to `'files'`, displays a false toast `"Download scan started — VORA will preview changes before moving anything"`, and sets `assistantStatus('tools')` (leaving the global status pill stuck on `"Executing tools"` indefinitely) without calling any backend API.
    - **Incomplete Action (`lines 185-192`)**: `"Emergency stop — halt all automations"` only calls `navigate('security')` instead of `triggerEmergencyStop()` (inconsistent with `Ctrl+Shift+X` and TopBar's Stop button).
- **`frontend/src/components/ui.tsx`**: Pure UI primitives (`Button`, `IconButton`, `Badge`, `StatusPill`, `Card`, `SectionHeader`, `Toggle`, `Tabs`, `Kbd`, `ProgressBar`, `MeterRow`, `StatTile`, `EmptyState`, `Callout`, `SearchInput`, `Modal`, `Spinner`, `CopyButton`, `RiskBadge`, `StepStatusBadge`, `Divider`, `Chip`). Note: `CopyButton` (`line 468`) ignores clipboard errors and sets `copied = true` even if `navigator.clipboard` is unavailable or rejects.
- **`frontend/src/components/charts.tsx`**: Pure SVG `Sparkline`, `MiniBars`, `Donut`, `DualSpark`, `TrendDelta`. Handles empty arrays cleanly. Note: `MiniBars` accepts `labels` prop (`line 82`) which is unused; `Sparkline` gradient `id` (`line 23`) collides if two sparklines share the same color and array length (though no functional crash).
- **`frontend/src/components/Markdown.tsx`**: Memoized single-pass renderer supporting headings, lists, blockquotes, tables, code blocks, `expand` blocks, `resources`, `diagram` (`SignalFlowDiagram` — hardcoded 50 Hz / 120 Hz Fourier SVG), and `math` (`dangerouslySetInnerHTML`, `line 104`, which would pose an XSS risk if untrusted HTML were ever placed inside a ```` ```math ```` fence).

---

## 4. Screen-by-Screen Functional Audit (All 15 Routes)

### 4.1 `Welcome.tsx` (`#/welcome` — default route)
- **Integration**: **None (100% local state)**.
- **Details**: Step 1 (`INTERESTS` chips), Step 2 (`Test your microphone` button + checkbox), Step 3 (`confirmDestructive` and `trayLaunch` toggles) never call any backend endpoint.
- **Discrepancies / Fake UX**:
  - Clicking `"Test your microphone"` (`lines 100-103`) toggles CSS `.wave-bar` animation and sets `assistantStatus('listening')` without calling `voiceApi.transcribe` or checking `voiceStatus`.
  - Voice checkbox (`line 133`) is uncontrolled (`<input type="checkbox" />` with no `checked`/`onChange`).
  - Clicking `"Start using VORA"` (`lines 190-194`) fires a false toast `"Efficiency mode is active — N workspaces configured"` without calling `updateBackendSettings` or filtering sidebar workspaces.

### 4.2 `Chat.tsx` (`#/chat` and `#/learn`)
- **Integration**: **Partial (`voraChatApi.send`, `voiceApi.transcribe`, `voiceApi.speak`, `tasksApi.approve`, `tasksApi.cancel`)**.
- **Loading / Error / Empty States**: Empty state (`EmptyState` with 3 prompt suggestions); skeleton shimmer while waiting; error toast + removal of empty assistant placeholder on failure.
- **Bugs & Disconnected Elements**:
  - **Conversation list & persistence broken (`lines 27, 81-87, 171`)**: Reads `conversations` from `mock.ts` (`[]`). Never fetches conversation history from backend (no `GET /api/conversations` exists in `main.py`, though `GET /api/memory?category=conversations` does). Never saves `res.conversation_id` returned by `POST /api/chat` back into `convId`, so `active.id` remains `'new'` and every message starts a separate conversation in SQLite.
  - **Fallback to non-existent `/v1/chat/completions` (`lines 210-250`)**: In `'auto'` mode, if `voraChatApi.send` fails with a fallbackable error, it falls through to `api.chat.stream` (`/v1/chat/completions`), which does not exist in `backend/app/main.py` (producing an opaque 404 or `BACKEND_NOT_CONNECTED` error).
  - **Disconnected controls**:
    - `Model selector` (`MODELS`, `lines 47-51, 712-740`) and `Reasoning` toggle (`line 703`) are local state only — `voraChatApi.send` always sends `{ execute: true, use_ai_fallback: true }` without model selection.
    - `Attach files` (`line 668`): No `onClick` handler (dead button).
    - `Regenerate` (`line 538`): Fake toast `"Regenerating — Drafting an alternative answer…"`, does not re-send.
    - `Delete conversation` (`line 450`): Fake toast `"Requires confirmation"`, does not delete.
    - `Load earlier messages · virtualized history` (`lines 472-481`): Only hides itself (`setShowEarlier(true)`), loads nothing.
    - `Save to Library` (`line 541`), `Open in Explain mode` (`line 544`), `Export` (`line 550`): Navigate away without passing the active message/conversation context!
  - **Task panel (`lines 564-647`)**: Displays `activeTask` (`tasks.find(...) ?? tasks[0]`) with real Approve/Reject/Cancel buttons, but does not poll `tasksApi.get` if a task stays in `running`/`queued` state.

### 4.3 `Explain.tsx` (`#/explain`)
- **Integration**: **None (100% mocked/static)**.
- **Details**: Reads empty `lectureMeta` and `lectureSections` from `mock.ts`.
- **Disconnected Elements**:
  - `Whiteboard` (`lines 166-199`) unconditionally renders a hardcoded Fourier transform `SignalFlowDiagram`, hardcoded SVG annotations (`"the 50 Hz peak we mixed in"`), and hardcoded lecture notes (`"Leakage ≈ the seam..."`) even when `"No lecture loaded"` is shown!
  - Whiteboard tool buttons (`Pen`, `Highlighter`, `Text`, `Shapes`, `Eraser`, `lines 172-176`) have no `onClick` handlers.
  - `Dictate a question` (`line 88`) fires a fake toast `"Voice ready"` without calling `voiceApi.transcribe`.
  - `Ask` input (`lines 63-68, 146-154`) appends to local `asked[]` and shows a fake toast `"Question queued — VORA will answer right after this section"`.
  - Playback bar (`lines 203-251`) uses hardcoded `TOTAL = 32 * 60` and `sectionBounds` on a 1s local interval.

### 4.4 `Exports.tsx` (`#/exports`)
- **Integration**: **Partial (`docsApi.list`, `docsApi.generate`)**.
- **Bugs & Disconnected Elements**:
  - `docsApi.list()` (`lines 45-61`): Hardcodes `format: 'pdf'` for all files and reads `d.created_at ?? 'Saved locally'`, missing `modified_at` and `format` returned by `doc_gen.list_documents()` (`backend/engines/doc_gen.py:418-427`).
  - `generate()` (`lines 67-107`):
    - Hardcodes `title: 'Fourier transforms — study notes'` and `content: 'Generated from VORA Export Center...'` instead of real lesson/chat content.
    - Maps `'podcast'` and `'video'` formats to `docFmt = 'txt'` (`line 75`) — **no podcast audio or video generation exists**.
    - Does not check `res.ok === false` (which `doc_gen.generate_document` returns with HTTP 200 on error), falsely marking failed jobs as `'completed'`.
    - When disconnected (`backendStatus !== 'connected'`), runs a simulated `setInterval` progress bar (`lines 110-135`) and fires a fake success toast `"Saved to Downloads/Vora Exports"`.
  - `Preview` card (`lines 260-331`) is 100% hardcoded static `"The Fourier Transform"` / `"Dec 17, 2026"` HTML/SVG.
  - `Resolution` buttons (`720p`, `1080p`, `lines 227-231`) have no `onClick` handler.
  - `Download` (`line 383`) and `Retry` (`line 388`) buttons in the Queue & History table are no-op fake toasts.

### 4.5 `Library.tsx` (`#/library`)
- **Integration**: **None (100% mocked)**.
- **Details**: Reads `conversations` and `lessons` from `mock.ts` (`[]`). Always displays `EmptyState` (`"Nothing here yet"`) and `"0 saved conversations"`. Zero API calls.

### 4.6 `Overview.tsx` (`#/overview`)
- **Integration**: **Partial (`AppContext` live metrics, tasks, approvals, control mode, active window, activities)**.
- **Bugs & Static Elements**:
  - **Active Window field mismatch (`line 334`)**: Reads `activeWindow.process || activeWindow.app_name || 'Window'`. When `refreshActiveWindow()` fetches `GET /api/system/active-window`, the backend returns `process_name` (`backend/engines/desktop_vision.py:155`), causing `Overview` to display `'Window'` instead of the actual process name (though WS ticks populate `activeWindow.process`).
  - **Stale health snapshot**: `systemStatus` (`"All systems nominal"`, `uptimeLabel`, `ollama_available`, `voice_available`) is fetched once at initial `checkBackendHealth` and never refreshed automatically.
  - **Hardcoded copy & metrics**:
    - Header (`lines 115-118`) hardcodes `"Good evening"` and `"nothing needs you right now"` even when `pendingApprovals.length > 0` or during daytime.
    - `Temperature` (`line 411`) always reads `systemSnapshot.temperatureC` (`0°C`).
    - `Automations saved` (`line 415`) is hardcoded `'0 h this month'`.
    - Tip card (`lines 421-431`) references nonexistent `"prepare my study session"` / `"Fourier lesson"` workflow.
    - Offline fallback renders `automationRuns` failed card with fake `Retry` / `Dismiss` toasts (`lines 199-212`).

### 4.7 `System.tsx` (`#/system`)
- **Integration**: **Partial (`systemApi.metrics` polling + `AppContext` `/ws/system` WebSocket)**.
- **Real-Time & Performance Profile Bugs**:
  - **Unconditional WebSocket vs Efficiency Mode**: `AppContext` streams `/ws/system` every 1.5s even when `perfMode === 'efficiency'`, contradicting `"Efficiency default: static read-outs, zero background cost"` (`line 345`).
  - **Duplicate Fetch on Mount & Live Modes (`lines 39-93`)**: `System.tsx` calls `systemApi.metrics()` immediately on mount (even when `live === 'off'` or `perfMode === 'efficiency'`), and in `Balanced`/`Enhanced` with `1s` or `5s` selected, runs HTTP `setInterval` polling **simultaneously** with `AppContext`'s `/ws/system` WebSocket!
- **Static / Unpopulated Cards**:
  - `TOP_PROCESSES` (`line 16`): Hardcoded `[]` — never fetched.
  - `Per-core load` (`lines 183-194`): `LiveSystemMetrics` has no per-core CPU list, so it always renders `"No core telemetry available"` and `"{cpuPercent}% of 0 cores"`.
  - `Memory` (`line 220`): Hardcodes `"12-hour trend"` label for in-memory session sparkline.
  - `Storage` (`lines 236-258`): Hardcodes `"SYSTEM (C:)"` and always renders `"No storage volumes reported"` because `LiveSystemMetrics` only has aggregate `disk_used_gb` / `disk_total_gb`.
  - `Battery` (`lines 304-305`): `"Full in"` and `"Cycle health"` hardcoded `'—'`.
  - `Temperature` (`lines 314-335`): Hardcoded static bar chart (`[3, 5, 8, 12, 16, 14, 10, 6]`), `0°C`, `'0 rpm'` fan, `'quiet-bias'` policy.
  - `Session CPU time` (`line 341`): Hardcoded `'0:04'`.

### 4.8 `Files.tsx` (`#/files`)
- **Integration**: **Broken search + Partial `organize` / `open`**.
- **Critical Bug (`Files.tsx:97-116` & `lib/api.ts:332`)**:
  - `filesApi.search` calls `POST /api/files/search` (`backend/app/main.py:641-644`), which returns `{"results": res}`. `Files.tsx` reads `res.files ?? []`, which is **always `undefined`**, so the file browser always shows `"No files match this view."` when connected!
  - Also reads `f.modified ?? f.mtime ?? 'Recent'`, missing `modified_at` returned by `file_manager.py:100`.
- **Disconnected / Fake Elements**:
  - `runOrganize(command)` (`lines 135-175`): Completely ignores `command` (`"Find duplicate downloads"`, `"Show the largest folders"`, etc.) and always calls `filesApi.organize({ directory: '.', execute: false })`.
  - `executePlan()` (`lines 177-197`): Calls `filesApi.organize({ directory: '.', execute: true })` when connected (without refreshing `liveFiles` afterward), and fakes `"Changes applied — Journal saved"` when disconnected.
  - Modal text (`lines 442, 457`) hardcodes `"20 items in Downloads"` and `"612 MB → 0 MB loose"`.
  - `"Plan for {selected.length} selected"` (`line 258`) reads empty `pendingFileChanges` from `mock.ts`.
  - `Inline preview` (`lines 354-357`) is a static placeholder box.
  - `createDir`, `rename`, `move`, `copy`, `remove` in `filesApi` have zero UI controls.

### 4.9 `Apps.tsx` (`#/apps`)
- **Integration**: **Implemented (`appsApi.installed`, `appsApi.running`, `appsApi.launch`, `appsApi.close`)**.
- **Launch Feedback & UX**:
  - Displays `lastResult` banner distinguishing `success` (`verified: true`), `unconfirmed` (`verified: false`), and `failed` states (`lines 35-40, 100-126, 175-201`).
- **Bugs & Disconnected Elements**:
  - **False success on close failure (`lines 94-98`)**: `appsApi.close(name)` returns HTTP 200 with `{ ok: false, error: ... }` if `taskkill` fails (`backend/engines/app_control.py:660-668`). `Apps.tsx` ignores `res.ok`, removes the app from `running`, and toasts `"${name} closed"`.
  - **Force kill modal (`lines 409-416`)**: Calls `appsApi.close(confirmKill)` when connected without updating `running` state; when disconnected, shows fake `"terminated"` toast.
  - **Missing CPU telemetry (`line 75`)**: Reads `match?.cpu`, which is not returned by `list_running_apps()` (`app_control.py:141-150`), so CPU always shows `0%`. Every installed app is hardcoded `category: 'system'` (`line 73`).
  - **Input box (`lines 152-163`)**: `toggleApp(appNameInput.trim(), appNameInput.trim())` uses raw input as `id`, which never matches `inst-${idx}-${key}` in `running`, so typing a running app's name always attempts to launch rather than close.
  - **Mock-only panels (`lines 255-315, 371-394`)**: `Workspace profiles` and `Application groups` are disabled in live mode (`backendMode !== 'mock'`) and `launchProfile` modal only fires a fake toast.

### 4.10 `Automations.tsx` (`#/automations`)
- **Integration**: **Partial (reads `AppContext.tasks` for `liveRuns` only when mock workflows exist — wait: BUG!)**.
- **CRITICAL VISIBILITY BUG (`Automations.tsx:40, 83, 158-165`)**:
  - `workflows` imported from `mock.ts` is `[]`, so `wf` (`line 83`) is **ALWAYS `undefined`**!
  - Line 158 checks `if (!wf)` and renders `<EmptyState title="No workflows yet" />` — **completely hiding `runs` (`liveRuns` derived from `AppContext.tasks`)**! Even when real tasks exist in `AppContext.tasks`, `Automations.tsx` renders `"No workflows yet"` and never shows the run timeline!
- **Disconnected Elements**:
  - `"New workflow"` modal (`lines 282-323`): Trigger buttons, step chips (`+ Scan folder`, etc.), and name input have no state bindings or `onClick` handlers; `"Save draft"` only closes the modal and fires a fake toast (`line 319`).
  - `Pause workflow`, `Run now`, `Rerun`, `Retry`, `Details` buttons (`lines 179-184, 253-254, 270`) are fake toasts.

### 4.11 `WebAutomation.tsx` (`#/web-automation`)
- **Integration**: **Partial (`webApi.status`, `webApi.scrape`)**.
- **Bugs & Disconnected Elements**:
  - **False success on failed scrape (`lines 48-72`)**: `web_bridge.scrape_url` catches `(ValueError, RuntimeError)` and returns HTTP 200 `{ ok: false, error: "..." }` (`backend/engines/web_bridge.py:143-153`). `WebAutomation.tsx` does not check `res.ok`, so failed scrapes mark the step `done`, append an empty row, and toast `"Page scraped"`!
  - **Browser chrome (`line 146`)**: Hardcodes `'jobs.example.com/search'` whenever `steps.length > 0`.
  - **Row key bug (`lines 167, 253`)**: Uses `key={r.company}`; scraping the same site twice causes React duplicate key collisions.
  - **Disconnected controls**: `Pause`, `Resume`, `Stop`, `Save as workflow`, `Approve once`, `Not now` (`lines 120-130, 231-232`) are purely local UI state or fake toasts. `webApi.open` (`POST /api/web/open`) is unused.
  - Footer (`line 262`) hardcodes `"CSV lands in Downloads/Data · export.csv"` (backend actually writes JSON to `backend/web_scrapping/scraped_data.json`).

### 4.12 `Security.tsx` (`#/security`)
- **Integration**: **Partial (Real: Emergency Stop, Pending Task Approvals, SQLite Memory Inspector; Mocked: Permissions & Security Log)**.
- **Implemented Backend Integrations**:
  - `Emergency stop` / `Resume activity` -> `POST /api/emergency-stop`.
  - `Pending approvals` (`pendingApprovals` from `AppContext`) -> `POST /api/tasks/{id}/approve`.
  - `Local Memory` -> `GET /api/memory` (`memoryApi.search`) and `DELETE /api/memory/{category}/{id}` (`memoryApi.remove`).
- **Disconnected / Mocked Elements**:
  - `Permissions` card (`lines 38, 76-84, 119-150`): Uses empty `permissionRows` from `mock.ts` and local state only. Never calls `GET /api/security/actions` (`backend/app/main.py:586-591`), which exists on the backend specifically to expose `emergency_stop` and allowlisted actions with permission levels!
  - `Security log` card (`lines 281-301`): Uses empty `securityEvents` from `mock.ts` instead of backend `activities` (`event_type === 'security'` / `'task_approval'`).

### 4.13 `Activity.tsx` (`#/activity`)
- **Integration**: **Implemented (`activitiesApi.list`, `memoryApi.search('task_history')`, `AppContext.tasks`)**.
- **Bugs & Disconnected Elements**:
  - **Does not auto-refresh on live actions (`lines 49-89`)**: Only fetches once on mount/connection change; does not subscribe to `AppContext.activities` or provide a Refresh button.
  - **Schema mismatch (`lines 62-63`)**: Reads `item.application` and `item.error` top-level, whereas `db.list_activities()` (`backend/app/db.py:578-589`) stores them inside `metadata`. Errors from `activity_log` are therefore omitted.
  - **Broken category filter (`line 61`)**: Maps every non-`APPLICATION` activity to `'automation'`, making `Chat`, `Files`, `Security`, and `Export` filter chips ineffective for backend records.
  - **Hardcoded day (`line 96`)**: `liveTaskEvents` hardcodes `day: 'Today'` instead of `t.updated_at.slice(0, 10)`.
  - **No-op `Export log` button (`line 153`)**: Fires fake toast `"A signed CSV of this log will be written to Downloads/Data"` without exporting anything.

### 4.14 `Settings.tsx` (`#/settings`)
- **Integration**: **Partial (`Backend Endpoint` config, `Performance`, `Voice & input`, `offline_only`)**.
- **Implemented Backend Integrations**:
  - `Backend Endpoint`: `apiBaseUrl` & `backendMode` in `localStorage` + `checkBackendHealth()`.
  - `Performance`: `setPerfMode` + `updateBackendSettings({ performance_mode })`.
  - `Voice & input`: `voiceApi.status()`, `updateBackendSettings({ voice_mic, voice_enabled, voice_push_to_talk })`.
  - `Data & privacy`: `updateBackendSettings({ offline_only })`.
- **Disconnected / Local-Only Controls & Stale Copy**:
  - `General`: `launchAtLogin`, `tray`, `lang` are unpersisted local state; `Check now` (`line 151`) is a fake toast.
  - `Appearance`: `density` (`compact`) is unpersisted; `fontSize` slider (`line 295`) is **completely dead** (value is never applied to DOM/styles).
  - `Voice & input`: `ttsVoice` is local state only; `wake` state is inverted/unsynced from `voice_push_to_talk`.
  - `Models` (`lines 394-422`): `core`/`extended`/`remote` selector is local state only — never updates `local_ai_model`, `local_ai_enabled`, `local_ai_url`, `num_ctx`, `output_dir`, or `confirm_destructive` on `BackendSettings`.
  - `Permissions` (`lines 450-472`): Static hardcoded 7-row array.
  - `Data & privacy`: `telemetry` is local-only; `History retention` `<select>` has no `value` or `onChange`; `Storage location` is hardcoded `'C:\Users\You\AppData\Local\VORA'`; `Clear conversation history` & `Clear automation journals` (`lines 496-501`) are fake toasts.
  - `About` (`lines 506-541`): Outdated copy claiming `"This build is an interface prototype — conversations, automations, and metrics are simulated sample data with no backend services"`, and `View licenses` / `Feedback` buttons have no `onClick` handlers.

---

## 5. Mandatory Frontend-to-Backend Integration Table

> **Note on `Real Integration?` column:** Marked `Yes` where real HTTP/WebSocket calls to an existing `backend/app/main.py` endpoint occur for that feature, and `No` where the UI is static, mocked, no-op, or targets a non-existent endpoint. Partial nuances (e.g., contract bugs, missing error checks, or unpersisted sub-controls) are detailed in `Status` and `Notes`.

| Feature Name | Frontend Component (`frontend/src/...`) | Actual API Endpoint / WS URL Called | Backend Module (`backend/...`) | Real Integration? | Status | Notes |
|---|---|---|---|---|---|---|
| Onboarding Wizard | `screens/Welcome.tsx` | `None` | `None` | No | `MOCKED` | All 3 steps, mic animation, and toggles are local state; fake completion toast. |
| Backend Health & Status Probe | `state/AppContext.tsx`, `components/layout.tsx`, `screens/Settings.tsx` | `GET /api/health` | `backend/app/main.py`, `backend/engines/system_monitor.py`, `backend/engines/local_ai.py`, `backend/engines/voice_engine.py` | Yes | `IMPLEMENTED BUT UNTESTED` | Probes live backend; falls back to `mock` status in `auto` mode. |
| Backend Endpoint & Mode Config | `screens/Settings.tsx`, `lib/api/config.ts` | `GET /api/health` (on Apply/Check) | `backend/app/main.py` | Yes | `IMPLEMENTED BUT UNTESTED` | Persists `vora.apiBaseUrl` and `vora.backendMode` in `localStorage`. |
| Chat Command Execution & NLU | `screens/Chat.tsx`, `lib/api.ts` | `POST /api/chat` (fallback `POST /api/v1/chat/completions`) | `backend/app/main.py`, `backend/app/nlu.py`, `backend/app/orchestrator.py`, `backend/app/db.py`, `backend/engines/local_ai.py` | Yes | `PARTIALLY WORKING` | Executes NLU/orchestrator plans, but ignores model/reasoning toggles, never retains `conversation_id`, and falls back to non-existent `/v1/chat/completions`. |
| Chat History, Search & Persistence | `screens/Chat.tsx`, `lib/mock.ts` | `None` | `backend/app/db.py` (no list/get chat endpoint in `main.py`) | No | `NOT IMPLEMENTED` | Reads empty `mock.ts` arrays; Delete, Regenerate, Attach, Load Earlier are fake/no-op. |
| Voice Input (STT) & Speech Output (TTS) | `screens/Chat.tsx`, `screens/Settings.tsx`, `state/AppContext.tsx` | `GET /api/voice/status`, `POST /api/voice/transcribe`, `POST /api/voice/speak` | `backend/app/main.py`, `backend/engines/voice_engine.py` | Yes | `IMPLEMENTED BUT UNTESTED` | Wired in `Chat.tsx` and `Settings.tsx`; `Welcome.tsx` & `Explain.tsx` mic buttons are fake. |
| Explain / Lecture Mode & Whiteboard | `screens/Explain.tsx`, `components/Markdown.tsx` | `None` | `None` | No | `MOCKED` | Reads empty `lectureMeta`/`lectureSections` from `mock.ts`; static Fourier whiteboard & dead toolbar; fake Q&A. |
| Learning Library | `screens/Library.tsx` | `None` | `None` | No | `MOCKED` | Reads empty `lessons`/`conversations` from `mock.ts`; always shows empty state. |
| Content Export (Document List & Generate) | `screens/Exports.tsx`, `lib/api.ts` | `GET /api/docs/list`, `POST /api/docs/generate` | `backend/app/main.py`, `backend/engines/doc_gen.py`, `backend/app/db.py` | Yes | `PARTIALLY WORKING` | Hardcodes Fourier title/content; maps podcast/video to `.txt`; ignores `res.ok === false`; offline runs fake progress; Download/Retry are no-ops. |
| Dashboard Overview & Quick Actions | `screens/Overview.tsx`, `state/AppContext.tsx` | `GET /api/health`, `WS /ws/system`, `GET /api/system/active-window`, `GET /api/activities`, `GET /api/tasks` | `backend/app/main.py`, `backend/engines/system_monitor.py`, `backend/engines/desktop_vision.py`, `backend/app/orchestrator.py`, `backend/app/db.py` | Yes | `PARTIALLY WORKING` | Live CPU/RAM/disk/net/tasks/activities/control work, but `activeWindow.process_name` mismatches `.process`, temperature/time-saved are hardcoded, and health isn't refreshed. |
| System Monitor (Live Telemetry & Charts) | `screens/System.tsx`, `state/AppContext.tsx`, `components/charts.tsx` | `WS /ws/system?interval=1.5`, `GET /api/system/metrics` | `backend/app/main.py`, `backend/engines/system_monitor.py` | Yes | `PARTIALLY WORKING` | WS bypasses `efficiency` mode; duplicate WS+HTTP polling in `1s`/`5s` mode; cores, volumes, processes, temp, fan, CPU time are static/empty. |
| Active Window Inspection | `state/AppContext.tsx`, `screens/Overview.tsx` | `GET /api/system/active-window`, `WS /ws/system` | `backend/app/main.py`, `backend/engines/desktop_vision.py`, `backend/engines/system_monitor.py` | Yes | `PARTIALLY WORKING` | `GET /api/system/active-window` returns `process_name`, but `Overview.tsx` checks `process` / `app_name`. |
| File Search & Browser | `screens/Files.tsx`, `lib/api.ts` | `POST /api/files/search` | `backend/app/main.py`, `backend/engines/file_manager.py` | Yes | `BROKEN` | `backend/app/main.py:644` returns `{"results": res}`, while `Files.tsx:101` reads `res.files ?? []` -> always empty! |
| File Open | `screens/Files.tsx`, `lib/api.ts` | `POST /api/files/open` | `backend/app/main.py`, `backend/engines/file_manager.py` | Yes | `BROKEN` | Reachable only if a file row exists, which is blocked by the broken `files/search` response key. |
| File Organize Preview & Execute | `screens/Files.tsx`, `lib/api.ts` | `POST /api/files/organize` | `backend/app/main.py`, `backend/engines/file_manager.py`, `backend/app/security.py` | Yes | `PARTIALLY WORKING` | Ignores NL command text (`directory: '.'` hardcoded); modal copy hardcoded (`"20 items in Downloads"`); offline simulates success. |
| File Create / Rename / Move / Copy / Delete | `lib/api.ts` (`filesApi`), `screens/Files.tsx` | `None` called by UI (`DELETE /api/files/delete` body mismatch in `lib/api.ts`) | `backend/app/main.py`, `backend/engines/file_manager.py` | No | `NOT IMPLEMENTED` | Helpers exist in `lib/api.ts` (with broken `DELETE` body vs query param contract), but zero UI triggers exist. |
| Installed & Running App Discovery | `screens/Apps.tsx`, `lib/api.ts` | `GET /api/applications`, `GET /api/apps/running` | `backend/app/main.py`, `backend/engines/app_control.py`, `backend/app/db.py` | Yes | `PARTIALLY WORKING` | Real discovery/process list; `cpu` is always `0%` (not in backend payload) and `category` is hardcoded `'system'`. |
| Application Launch & Close | `screens/Apps.tsx`, `lib/api.ts` | `POST /api/applications/launch`, `POST /api/apps/close` | `backend/app/main.py`, `backend/engines/app_control.py`, `backend/app/security.py`, `backend/app/db.py` | Yes | `PARTIALLY WORKING` | Launch checks `res.verified`; `appsApi.close` ignores `res.ok === false`; `confirmKill` doesn't update `running`; offline fakes success. |
| App Workspace Profiles & Groups | `screens/Apps.tsx` | `None` | `None` | No | `MOCKED` | Disabled in live mode; `mock.ts` arrays are empty; `launchProfile` modal shows fake toast. |
| Task Orchestration, Approvals & Cancel | `state/AppContext.tsx`, `screens/Chat.tsx`, `screens/Overview.tsx`, `screens/Security.tsx` | `GET /api/tasks`, `POST /api/tasks/{id}/approve`, `POST /api/tasks/{id}/cancel` | `backend/app/main.py`, `backend/app/orchestrator.py`, `backend/app/security.py` | Yes | `IMPLEMENTED BUT UNTESTED` | Real task listing/approval/cancel; `tasksApi.get` is unused (no live polling for background tasks). |
| Automation Workflows & Run Timeline | `screens/Automations.tsx` | `None` (reads `AppContext.tasks` in memory) | `backend/app/orchestrator.py` (no workflow CRUD backend) | No | `BROKEN` | Empty `workflows` (`mock.ts`) makes `if (!wf)` short-circuit to `<EmptyState>`, hiding `liveRuns` from `AppContext.tasks`; builder modal is fake. |
| Web Connectivity & URL Scraping | `screens/WebAutomation.tsx`, `lib/api.ts` | `GET /api/web/status`, `POST /api/web/scrape` | `backend/app/main.py`, `backend/engines/web_bridge.py`, `backend/app/db.py` | Yes | `PARTIALLY WORKING` | `scrape` ignores `res.ok === false` (false success toast); browser chrome/Pause/Resume/Stop/Save/Approve controls are fake/local. |
| Computer Control Mode (Start/Pause/Stop) | `state/AppContext.tsx`, `screens/Overview.tsx`, `components/layout.tsx` | `GET /api/control/status`, `POST /api/control/start`, `POST /api/control/pause`, `POST /api/control/stop` | `backend/app/main.py`, `backend/app/orchestrator.py`, `backend/app/db.py` | Yes | `IMPLEMENTED BUT UNTESTED` | Wired in `AppContext` and `Overview.tsx`; mode badge shown in `TopBar`. |
| Emergency Stop & Resume | `state/AppContext.tsx`, `components/layout.tsx`, `screens/Security.tsx`, `screens/Overview.tsx`, `App.tsx` | `POST /api/emergency-stop` | `backend/app/main.py`, `backend/app/security.py`, `backend/app/orchestrator.py`, `backend/engines/input_control.py` | Yes | `IMPLEMENTED BUT UNTESTED` | Wired via `TopBar`, `HaltedBanner`, `Security.tsx`, `Overview.tsx`, `Ctrl+Shift+X` (`CommandPalette` entry only navigates!). |
| Security Permissions & Security Log | `screens/Security.tsx` | `None` (`GET /api/security/actions` unused) | `backend/app/main.py`, `backend/app/security.py` | No | `MOCKED` | Reads empty `permissionRows` and `securityEvents` from `mock.ts`; ignores `GET /api/security/actions` and `/api/activities`. |
| Local SQLite Memory Inspector | `screens/Security.tsx`, `lib/api.ts` | `GET /api/memory`, `DELETE /api/memory/{category}/{id}` | `backend/app/main.py`, `backend/app/db.py` | Yes | `IMPLEMENTED BUT UNTESTED` | Searches and deletes SQLite memory records across categories. |
| Activity Timeline & Export | `screens/Activity.tsx`, `state/AppContext.tsx`, `lib/api.ts` | `GET /api/activities`, `GET /api/memory?category=task_history` | `backend/app/main.py`, `backend/app/db.py` | Yes | `PARTIALLY WORKING` | Loads history on mount only; misses nested `metadata.error`/`metadata.application`; category filter broken; `Export log` is a fake toast. |
| Settings Persistence | `screens/Settings.tsx`, `state/AppContext.tsx`, `lib/api.ts` | `GET /api/settings`, `PUT /api/settings` | `backend/app/main.py`, `backend/app/db.py` | Yes | `PARTIALLY WORKING` | Syncs `performance_mode`, `voice_*`, `offline_only`; ignores `local_ai_*`, `num_ctx`, `output_dir`, `confirm_destructive`; General/Appearance/Models/Data clear are local/fake. |
| Desktop Vision & Cooperative Mouse/Keyboard UI | `lib/api.ts` (`visionApi`) | `None` called by UI (`POST /api/vision/screenshot`, `GET /api/vision/windows`, `POST /api/vision/input` unused) | `backend/app/main.py`, `backend/engines/desktop_vision.py`, `backend/engines/input_control.py` | No | `NOT IMPLEMENTED` | `visionApi` helpers exist in `lib/api.ts` but are not imported by any screen/component. |
| Notifications Panel | `components/layout.tsx` | `None` | `None` | No | `MOCKED` | Reads empty `notifications` from `mock.ts`. |
| Unused OpenAI/RAG/ML Client (`api`) | `lib/api/endpoints.ts`, `lib/api/mockFallback.ts` | `/capabilities`, `/v1/*` (none exist in backend) | `None` | No | `NOT IMPLEMENTED` | Parallel dead API layer targeting nonexistent `/v1/*` endpoints. |

---

## 6. Cross-Cutting Behavioral Evaluation

### 6.1 Loading, Error, and Empty States
- **Loading States**: `App.tsx` renders `ScreenLoader` skeleton during lazy chunk load; `Chat.tsx` renders `.msg-skeleton` while awaiting `/api/chat`; `Security.tsx` shows `'Searching…'` on `memLoading`. However, `Apps.tsx` (installed app discovery via PowerShell `Get-StartApps`, which can take several seconds), `Files.tsx` (recursive `os.walk`), `Activity.tsx`, `Exports.tsx`, and `Overview.tsx` have **no loading indicators** during initial data fetches — they silently show their empty states (`"No applications detected"`, `"No files match this view."`, etc.) until requests resolve.
- **Error States**:
  - `AppContext.tsx` displays `HaltedBanner` offline bar when `backendStatus === 'error'` (`backendMode === 'live'`), and `Chat.tsx` shows a disconnected banner in `'mock'`/`'error'` states.
  - Conversely, `AppContext` `refresh*` methods, `Files.tsx` search (`line 117`), `Apps.tsx` initial fetch (`line 84`), `Exports.tsx` list (`line 61`), `Activity.tsx` fetch (`line 85`), `Security.tsx` memory load (`line 51`), and `Settings.tsx` voice status (`line 96`) silently swallow errors (`catch(() => {})`) with zero user-facing error state.
  - HTTP 200 `{ ok: false, error: ... }` responses from `docs_generate`, `web_scrape`, and `apps_close` are not checked, causing false success toasts.
- **Empty States**: `EmptyState` components are cleanly implemented in `Chat.tsx`, `Library.tsx`, `Explain.tsx`, `Automations.tsx`, `Activity.tsx`, and inline empty rows exist in `Exports.tsx`, `Files.tsx`, `Apps.tsx`, `WebAutomation.tsx`, `Security.tsx`.

### 6.2 Real-Time Updates (WebSocket vs Polling & Performance Profile Gating)
- **WebSocket (`/ws/system?interval=1.5`)**: Opened in `AppContext.tsx:352-383` unconditionally upon `backendStatus === 'connected'` (when `backendMode !== 'mock'`). It does **not** pause in `'efficiency'` mode, has no reconnect-on-close logic, and continues running regardless of which screen is visible.
- **HTTP Polling (`System.tsx:39-93`)**: Fires an immediate `GET /api/system/metrics` on mount even when `live === 'off'` or `perfMode === 'efficiency'`, and creates a second concurrent metric loop (`1000ms` or `5000ms`) alongside the active `/ws/system` WebSocket when `live !== 'off'`.
- **No Real-Time Updates for Tasks/Activities**: `tasks` and `activities` are never polled or pushed via WebSocket; newly logged backend activities or background task transitions are invisible until a manual refresh or page reload.

### 6.3 Launch Feedback & Command Execution UX
- **Application Launch (`Apps.tsx`)**: Best-implemented UX in the frontend — clearly distinguishes `verified: true` (`success`), `verified: false` (`unconfirmed`), and errors (`failed`) via `lastResult` banner and toasts. Weakened by lack of loading state during discovery/launch, unchecked `res.ok` on `appsApi.close`, and fake success in mock/disconnected fallback.
- **Chat Command Execution (`Chat.tsx`)**: Renders `res.task` step progress and approval gates (`Approve` / `Reject` / `Cancel`), and shows `source` / `intent` badges (`deterministic` vs `local_ai`). Weakened by static `task` snapshot (no polling if async), lost `conversation_id`, and unreachable model/reasoning settings.

---

## 7. Classified Findings (Critical / High / Medium / Low)

### Critical

1. **[CRIT-01] `Files.tsx` File Search Reads Wrong JSON Key (`res.files` vs `res.results`), Breaking File Manager**
   - **Location:** `frontend/src/screens/Files.tsx:101`, `frontend/src/lib/api.ts:332` vs `backend/app/main.py:641-644`
   - **Evidence:** `backend/app/main.py:644` returns `return {"results": res}`. `filesApi.search` (`lib/api.ts:332`) types `{ files: Array<Record<string, unknown>> }` and `Files.tsx:101` reads `(res.files ?? [])`, which is always `undefined`. Additionally, `Files.tsx:109` reads `f.modified ?? f.mtime` while `file_manager.py:100` returns `modified_at`.
   - **User Impact:** File Manager always shows `"No files match this view."` (0 items) when connected to the live backend, making file browsing and opening completely non-functional.
   - **Recommendation:** Align `filesApi.search` and `Files.tsx` to read `res.results` and `f.modified_at`, and display a loading/error state on search failure.
   - **Dependencies:** None (standalone frontend/schema fix).

2. **[CRIT-02] `Automations.tsx` Empty `workflows` Short-Circuits Rendering of Live Tasks**
   - **Location:** `frontend/src/screens/Automations.tsx:40, 82-84, 158-165`
   - **Evidence:** `workflows` from `lib/mock.ts:101` is `[]`, making `wf` (`line 83`) always `undefined`. Line 158 `if (!wf)` unconditionally renders `<EmptyState title="No workflows yet" />`, skipping the entire `runs` view (`lines 204-276`) even when `liveRuns` (derived from `AppContext.tasks`) is populated.
   - **User Impact:** The Automation Center never displays any live or completed tasks/runs from the backend; users see an empty screen and non-functional `"New workflow"` modal.
   - **Recommendation:** Render `liveRuns` independently of `workflows` (or remove the `if (!wf)` guard when `runs.length > 0`) and wire workflow/task execution cleanly.
   - **Dependencies:** Backend workflow persistence if saved workflows are desired.

3. **[CRIT-03] `Chat.tsx` Discards `conversation_id` and Uses Empty `mock.ts` History**
   - **Location:** `frontend/src/screens/Chat.tsx:27, 81-87, 171-188` vs `backend/app/main.py:435-445` & `backend/app/db.py:169-218`
   - **Evidence:** `Chat.tsx` initializes `conversations` from `mock.ts` (`[]`) and keeps `convId === 'new'`, passing `conversation_id: null` (`line 171`) on every `voraChatApi.send` call without storing `res.conversation_id` from the response.
   - **User Impact:** Multi-turn conversation state in SQLite is fragmented into a new conversation on every single message, and users cannot view, resume, or delete past conversations.
   - **Recommendation:** Store `res.conversation_id` into `convId`/sidebar list after the first reply, and add/wire `GET /api/conversations` + `GET /api/conversations/{id}/messages` + `DELETE /api/conversations/{id}` endpoints.
   - **Dependencies:** Backend conversation list/get/delete endpoints in `backend/app/main.py` (currently only `db.py` methods exist).

---

### High

4. **[HIGH-01] Unconditional `/ws/system` WebSocket Bypasses `Efficiency` Profile + Duplicate Polling in `System.tsx`**
   - **Location:** `frontend/src/state/AppContext.tsx:118, 214-222, 352-383` and `frontend/src/screens/System.tsx:37-93`
   - **Evidence:** `AppContext` connects to `/ws/system?interval=1.5` whenever `backendStatus === 'connected'` without checking `perfMode`. `AppContext` also initializes `perfMode` to `'efficiency'` (`line 118`) without syncing from `backendSettings.performance_mode` (`'balanced'`). Meanwhile, `System.tsx` fires `systemApi.metrics()` on mount regardless of `live === 'off'`/`perfMode`, and runs a parallel `setInterval` (`1s`/`5s`) alongside the active WebSocket.
   - **User Impact:** Efficiency mode's promise of zero background polling is broken; balanced/enhanced modes double-poll `/api/system/metrics` and `/ws/system` simultaneously; backend `performance_mode` setting is ignored on startup.
   - **Recommendation:** Gate the `/ws/system` connection (or its interval) in `AppContext` on `perfMode !== 'efficiency'` and active monitor visibility, sync `perfMode` from `backendSettings` on load, and remove the redundant HTTP polling loop in `System.tsx`.
   - **Dependencies:** None.

5. **[HIGH-02] False Success Toasts & Ignored `{ ok: false }` Payloads Across `Exports`, `WebAutomation`, `Apps`, and `Files`**
   - **Location:** `frontend/src/screens/Exports.tsx:76-135`, `frontend/src/screens/WebAutomation.tsx:48-72`, `frontend/src/screens/Apps.tsx:94-98, 129-135, 409-416`, `frontend/src/screens/Files.tsx:170-197`
   - **Evidence:**
     - `Exports.tsx:76-98` does not check `res.ok === false` from `/api/docs/generate`, and when disconnected runs a fake timer ending in `"Export ready — Saved to Downloads/Vora Exports"`.
     - `WebAutomation.tsx:48-72` does not check `res.ok === false` from `/api/web/scrape` (`web_bridge.py:144-153`), marking failed scrapes `'done'` with a `"Page scraped"` success toast.
     - `Apps.tsx:95-98` ignores `res.ok === false` from `/api/apps/close`, removing the app from `running` and toasting `"closed"`; offline mode fakes launch/kill success.
     - `Files.tsx:170-197` fakes organization plan & `"Changes applied — Journal saved"` when disconnected.
   - **User Impact:** Users are explicitly misled into believing files were organized/exported, pages were scraped, or apps were launched/killed when operations actually failed or never ran.
   - **Recommendation:** Check `res.ok === false` on all 200-OK engine responses and surface `res.error` as errors; remove simulated success paths when `backendMode !== 'mock'` and `backendStatus !== 'connected'`.
   - **Dependencies:** None.

6. **[HIGH-03] Parallel Dead API Layer (`lib/api/endpoints.ts`) Targeting Non-Existent `/v1/*` Routes**
   - **Location:** `frontend/src/lib/api/endpoints.ts:1-242`, `frontend/src/lib/api/mockFallback.ts:1-148`, `frontend/src/screens/Chat.tsx:219-250`
   - **Evidence:** `endpoints.ts` defines `/capabilities` and 12 `/v1/*` endpoints absent from `backend/app/main.py`. `Chat.tsx` falls back from `/api/chat` to `api.chat.stream` (`/v1/chat/completions`) on fallbackable errors in `auto` mode.
   - **User Impact:** Confusing architecture and misleading secondary 404 errors during chat failures; dead code maintenance burden.
   - **Recommendation:** Remove or deprecate `lib/api/endpoints.ts` and `lib/api/mockFallback.ts` (keep `client.ts` and `config.ts`), and handle `/api/chat` offline/error states directly in `Chat.tsx`.
   - **Dependencies:** None.

7. **[HIGH-04] `filesApi.remove` Sends Body Instead of Query Parameters on `DELETE /api/files/delete`**
   - **Location:** `frontend/src/lib/api.ts:367-372` vs `backend/app/main.py:666-668`
   - **Evidence:** `filesApi.remove` sends `body: { path, confirm }` on `DELETE`, while FastAPI declares `path: str = Query(...), confirm: bool = Query(default=False)`.
   - **User Impact:** Calling `filesApi.remove` fails with HTTP 422 Unprocessable Entity (and file delete/rename/move/copy/create-dir have no UI in `Files.tsx`).
   - **Recommendation:** Pass `path` and `confirm` as URL query params in `filesApi.remove` and expose guarded file operations in `Files.tsx`.
   - **Dependencies:** None.

8. **[HIGH-05] `CommandPalette` Emergency Stop Only Navigates Instead of Triggering E-Stop; Organize Action Fakes Scan**
   - **Location:** `frontend/src/components/overlays.tsx:113-122, 185-192`
   - **Evidence:** Selecting `"Emergency stop — halt all automations"` (`line 191`) only runs `navigate('security')` without calling `triggerEmergencyStop()`. Selecting `"Organize my Downloads folder"` (`lines 117-121`) sets `assistantStatus('tools')` forever and shows a false toast `"Download scan started"`.
   - **User Impact:** A user invoking Emergency Stop from `Ctrl+K` expects immediate halt of all tasks/input, not passive navigation; Organize command leaves global status stuck on `"Executing tools"`.
   - **Recommendation:** Call `void triggerEmergencyStop()` in the CommandPalette E-Stop command (matching `Ctrl+Shift+X` and TopBar), and remove the fake `setAssistantStatus('tools')`/toast in `organize`.
   - **Dependencies:** None.

9. **[HIGH-06] `Exports.tsx` Hardcodes Content and Falsely Substitutes `.txt` for Podcast/Video**
   - **Location:** `frontend/src/screens/Exports.tsx:49-58, 75-81` vs `backend/engines/doc_gen.py:404-431`
   - **Evidence:** `Exports.tsx:75` converts `'podcast'` and `'video'` to `docFmt = 'txt'` and always submits hardcoded title `'Fourier transforms — study notes'` and placeholder content. `docsApi.list()` maps all items to `'pdf'` and ignores `modified_at`.
   - **User Impact:** Users cannot export actual chat/lesson content, cannot generate real audio podcasts or video lessons, and cannot download or retry exports from the UI.
   - **Recommendation:** Accept user/chat title & content in `Exports.tsx`, honor actual `format` (`pdf`/`docx`/`txt`), mark podcast/video as unimplemented until audio/video synthesis exists, and add a backend file-download endpoint or local open action.
   - **Dependencies:** Backend download endpoint or `filesApi.open` integration for generated files.

---

### Medium

10. **[MED-01] `Overview.tsx` Active Window Field Name Mismatch (`process_name` vs `process`) & Stale Health Status**
    - **Location:** `frontend/src/screens/Overview.tsx:120-122, 334, 410-416`, `frontend/src/state/AppContext.tsx:252-260` vs `backend/engines/desktop_vision.py:155`
    - **Evidence:** `GET /api/system/active-window` returns `process_name`, while `Overview.tsx:334` reads `activeWindow.process || activeWindow.app_name || 'Window'`. Also `systemStatus` (`uptime_seconds`, `ollama_available`, `voice_available`) is never refreshed after initial mount, and `temperatureC` (`0°C`) / `'0 h this month'` / `'Good evening'` are hardcoded.
    - **Recommendation:** Read `activeWindow.process_name ?? activeWindow.process`, remove hardcoded metrics, and periodically/on-focus refresh `/api/health`.

11. **[MED-02] `Security.tsx` Permissions & Security Log Are Mocked Despite Existing Backend Endpoints**
    - **Location:** `frontend/src/screens/Security.tsx:38, 119-150, 281-301` vs `backend/app/main.py:586-591, 696-702`
    - **Evidence:** `Security.tsx` uses empty `permissionRows` and `securityEvents` from `mock.ts` instead of calling `GET /api/security/actions` and filtering `GET /api/activities`.
    - **Recommendation:** Add `securityApi.actions()` in `lib/api.ts` to render live allowlisted actions/permissions and populate Security Log from `/api/activities`.

12. **[MED-03] `Activity.tsx` Stale Timeline, Missing `metadata.error`, Broken Category Chips, and Dead CSV Export**
    - **Location:** `frontend/src/screens/Activity.tsx:49-96, 153` vs `backend/app/db.py:578-589`
    - **Evidence:** Fetches once on mount (doesn't use `AppContext.activities`); reads top-level `item.error`/`item.application` instead of `item.metadata`; maps all non-`APPLICATION` events to `'automation'` (breaking `Chat`/`Files`/`Security`/`Export` filters); hardcodes `day: 'Today'` for `tasks`; `Export log` button is a fake toast.
    - **Recommendation:** Sync with `AppContext.activities`, read `metadata.error`/`metadata.application`, map `event_type` accurately to categories, parse `t.updated_at.slice(0, 10)`, and implement client-side CSV download.

13. **[MED-04] `System.tsx` Displays Empty/Hardcoded Cards (`cores`, `storageVolumes`, `TOP_PROCESSES`, `temperatureC`, `Session CPU time`)**
    - **Location:** `frontend/src/screens/System.tsx:16, 183-194, 220, 238-257, 304-341`
    - **Evidence:** Backend `SystemMetrics` lacks per-core CPU, per-volume disk, temperature, fan RPM, and top processes. `System.tsx` renders static `'0°C'`, `'0 rpm'`, `'0:04'`, static thermal bar chart, `"12-hour trend"`, `"SYSTEM (C:)"`, and `"No core telemetry available"`.
    - **Recommendation:** Either wire real backend data (`list_running_apps`, `psutil.cpu_percent(percpu=True)`, `psutil.disk_partitions()`) or remove/hide unsupported telemetry placeholders honestly.

14. **[MED-05] `Settings.tsx` Unsynced Controls (`Models`, `Appearance`, `General`, `Data`) and Outdated Prototype Text**
    - **Location:** `frontend/src/screens/Settings.tsx:98-110, 140-154, 294-296, 394-422, 450-541`
    - **Evidence:** `Models` selector never updates `local_ai_model`/`local_ai_enabled`; `fontSize` slider is never applied anywhere; `General` toggles, `History retention`, `telemetry`, `Clear history` buttons are local-only/fake toasts; `local_ai_url`, `num_ctx`, `output_dir`, `confirm_destructive` from `BackendSettings` are not exposed; `About` section still claims `"simulated sample data with no backend services"`.
    - **Recommendation:** Wire `BackendSettings` fields (`local_ai_model`, `local_ai_url`, `num_ctx`, `output_dir`, `confirm_destructive`) to `PUT /api/settings`, apply or remove `fontSize`, and update `About` copy.

15. **[MED-06] Missing Loading Indicators During Slow Initial Backend Fetches (`Apps`, `Files`, `Activity`, `Exports`)**
    - **Location:** `frontend/src/screens/Apps.tsx:50-88`, `Files.tsx:93-124`, `Activity.tsx:49-89`, `Exports.tsx:42-65`
    - **Evidence:** None of these screens track a `loading` boolean during initial mount fetches, causing empty-state text (`"No applications detected"`, etc.) to flash while PowerShell/disk scans run.
    - **Recommendation:** Add loading states/spinners while initial API calls are in flight and surface error banners on rejection.

16. **[MED-07] Completely Mocked Workspaces (`Welcome.tsx`, `Library.tsx`, `Explain.tsx`) & Unused `visionApi` (`desktop_vision` / `input_control`)**
    - **Location:** `frontend/src/screens/Welcome.tsx`, `Library.tsx`, `Explain.tsx`, `frontend/src/lib/api.ts:456-471`
    - **Evidence:** `Welcome`, `Library`, and `Explain` have zero backend calls (`Explain` renders hardcoded Fourier whiteboard/notes even when empty). Meanwhile `visionApi.screenshot`, `visionApi.windows`, and `visionApi.input` (for mouse/keyboard control) are defined in `lib/api.ts` but unused everywhere in the UI.
    - **Recommendation:** Persist onboarding completion/settings in `Welcome.tsx`, hide static Fourier content in `Explain.tsx` when no lecture is loaded, and add a Desktop Vision / Control panel if user-facing control testing is intended.

---

### Low

17. **[LOW-01] `Chat.tsx` Unwired Composer & Action Buttons + `Ctrl+Shift+.` / `Esc` Shortcut Gaps**
    - **Location:** `frontend/src/screens/Chat.tsx:450, 475, 538, 668`, `frontend/src/App.tsx:88, 110-114`
    - **Evidence:** `Attach files` button has no `onClick`; `Regenerate`, `Delete conversation`, and `Load earlier messages` are fake/no-ops; `Ctrl+Shift+.` is a no-op; `Esc` does not exit `Explain` mode as documented in `SHORTCUTS`.

18. **[LOW-02] `WebAutomation.tsx` Hardcoded Browser URL, Duplicate `r.company` Keys & `webApi.open` Unused**
    - **Location:** `frontend/src/screens/WebAutomation.tsx:146, 167, 253`
    - **Evidence:** Address bar hardcodes `'jobs.example.com/search'` whenever `steps.length > 0`; `rows.map` uses `key={r.company}` causing key collisions on repeat scrapes; Pause/Resume/Stop/Save/Approve buttons are local/fake.

19. **[LOW-03] `Apps.tsx` Input Bar Cannot Close Running Apps & `confirmKill` Doesn't Update UI List**
    - **Location:** `frontend/src/screens/Apps.tsx:157, 409-413`
    - **Evidence:** Typing an already-running app name into the quick-launch input passes raw text as `id`, which never matches `inst-${idx}-${key}` in `running`; confirming Force Quit via `confirmKill` does not remove the process from `running` state.

20. **[LOW-04] `NotificationsPanel` Reads Empty `mock.ts` Array & `Router` Always Starts on `Welcome`**
    - **Location:** `frontend/src/components/layout.tsx:34, 368-421`, `frontend/src/lib/router.tsx:7`
    - **Evidence:** Bell icon always shows 0 notifications (`mock.ts:127`); `parseHash()` defaults to `'welcome'` on every launch because onboarding state is not persisted.

21. **[LOW-05] `Markdown.tsx` Unsanitized `dangerouslySetInnerHTML` in `MathBlock` & `CopyButton` Optimistic State**
    - **Location:** `frontend/src/components/Markdown.tsx:103-105`, `frontend/src/components/ui.tsx:468-470`
    - **Evidence:** ```` ```math ```` blocks pass raw body text to `dangerouslySetInnerHTML`; `CopyButton` sets `copied = true` even if `navigator.clipboard.writeText` fails.

---

## 8. Prioritized Remediation Summary

1. **Fix broken API contracts (`CRIT-01`, `HIGH-04`)**: Fix `Files.tsx` (`res.results` & `modified_at`) and `filesApi.remove` query parameters.
2. **Unblock `Automations.tsx` & `Chat.tsx` persistence (`CRIT-02`, `CRIT-03`)**: Render `liveRuns` in `Automations.tsx` even without static `workflows`; preserve `conversation_id` across `Chat.tsx` turns and add backend conversation listing/loading.
3. **Eliminate false-success UX & enforce `Efficiency` gating (`HIGH-01`, `HIGH-02`, `HIGH-05`)**: Check `res.ok === false` on engine endpoints, remove fake offline success timers/toasts, wire CommandPalette E-Stop to `triggerEmergencyStop()`, and gate `/ws/system` + remove duplicate `System.tsx` polling.
4. **Retire dead `/v1/*` API layer (`HIGH-03`)**: Consolidate onto `voraApi` (`lib/api.ts`) and remove unused OpenAI/RAG stubs from `lib/api/endpoints.ts`.
5. **Complete partial integrations (`HIGH-06`, `MED-01`..`MED-07`)**: Fix `activeWindow.process_name`, wire `GET /api/security/actions` into `Security.tsx`, fix `Activity.tsx` metadata/categories/CSV export, expose all `BackendSettings` in `Settings.tsx`, and honestly gate/remove unimplemented prototype features (`Explain`, `Library`, podcast/video export).
