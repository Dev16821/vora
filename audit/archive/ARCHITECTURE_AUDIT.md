# VORA Architecture Audit

**Audit date:** 2026-12-18
**Repository:** `C:\Users\Deviprasad\Desktop\projects\VORA`
**Method:** read-only source inspection + live process/port inspection. No source was modified, no dependency installed.
**Supersedes:** the previous `audit/ARCHITECTURE_AUDIT.md` from the earlier audit cycle (not trusted; regenerated from source).

## 1. Actual stack and versions

| Layer | Source | Verified values |
|---|---|---|
| OS | live | Windows 11 Home Single Language, build 10.0.26300 |
| Python | live | 3.12.10 (`C:\Users\Deviprasad\AppData\Local\Programs\Python\Python312\python.exe`) |
| Backend framework | `backend/requirements.txt`, live imports | fastapi 0.168.1, uvicorn 0.57.0, pydantic 2.14.4, psutil 7.2.2, pytest 9.2.0 |
| Node | live | v26.15.0, npm 11.21.3 |
| Frontend | `frontend/package.json` | react ^18.3.1, react-dom ^18.3.1, lucide-react ^0.469.0, vite ^6.0.7, typescript ^5.7.2, tailwindcss ^3.4.17 |
| Desktop wrapper | repository | **NOT IMPLEMENTED** — no `src-tauri/`, no `Cargo.toml`, no `tauri.conf.json` anywhere |

The root `package-lock.json` is an empty stub (`{"name": "VORA", "lockfileVersion": 3, "packages": {}}`); there is no root `package.json`. The repository is not an npm workspace.

## 2. Entry points and process topology

- **Frontend entry:** `frontend/index.html:15` → `src/main.tsx` → `App.tsx` (hash router shell + global keyboard layer).
- **Backend entry:** `backend/app/main.py:896` `app = create_app()`; factory at `main.py:315`. Uvicorn target: `backend.app.main:app`.
- **Topology:** manual two-process dev split. Vite dev server on `0.0.0.0:3000` proxies `/api` and `/ws` to FastAPI on `127.0.0.1:8000` (`frontend/vite.config.ts:13-24`).
- **Live state during this audit:** a Vite dev server (PID 10428) was running early in the audit but had exited by the end; no backend process was listening on `:8000`, `:3000` at completion. There is no supervisor, no service, no desktop shell.
- **No ASGI lifespan handler** exists: `Database` is constructed eagerly inside `create_app()` (`main.py:337`) and never closed.

## 3. Module inventory

### Backend (`backend/`)
| Area | Files | Notes |
|---|---|---|
| Core app | `app/main.py` (896 L), `app/db.py` (~730 L), `app/models.py`, `app/nlu.py`, `app/orchestrator.py`, `app/security.py`, `app/__init__.py` | 44 HTTP routes + 1 WebSocket in `create_app()` |
| Engines | `engines/app_control.py`, `desktop_vision.py`, `doc_gen.py`, `file_manager.py`, `input_control.py`, `local_ai.py`, `system_monitor.py`, `voice_engine.py`, `web_bridge.py` | loaded dynamically via `_load_engine`/`_try_load_engine` (`main.py:50-62`); no `engines/__init__.py` |
| Data | `data/vora.db` | 9 tables (see §4) |
| Scraping | `web_scrapping/{internet_connection,scrapper,storage,scrape_web}.py`, `scraped_data.json`, `webscrapping.md` | duplicates `web_bridge` functionality |
| Orphans | `file_creation/choice.py` (1-line stub) | no `machine_learning/` content |
| Tests | `tests/test_core.py`, `test_ai_doc_engines.py`, `test_os_engines.py`, `test_phase1_apps.py`, `test_phase2_system_monitor.py` | 59 collected tests |

### Frontend (`frontend/src/`)
| Area | Files | Notes |
|---|---|---|
| Shell/state | `App.tsx`, `main.tsx`, `state/AppContext.tsx`, `styles/globals.css` | global state: backend status, tasks, metrics, settings |
| API layer | `lib/api.ts` (active VORA client) + `lib/api/{index,config,client,endpoints,mockFallback,types}.ts` | two parallel clients: VORA `/api/*` and legacy `/v1/*` scaffolding |
| Data | `lib/mock.ts` (all exports empty/zeroed), `lib/types.ts`, `lib/router.tsx`, `lib/focusSearch.ts` | 12/14 screens import `mock.ts` |
| Components | `components/{ui,charts,Markdown,layout,overlays}.tsx` | no chart library; hand-rolled SVG |
| Screens | 14 modules for 15 routes (`#/chat` and `#/learn` share `Chat.tsx`) | lazy-loaded |
| Tests | none | no test or lint script in `package.json` |

## 4. Persistence (read-only SQLite inspection of `backend/data/vora.db`)

| Table | Rows | Note |
|---|---:|---|
| app_registry | 137 | discovered apps with aliases |
| activity_log | 45 | effective activity store |
| messages | 40 | conversation messages |
| conversations | 20 | |
| task_history | 16 | written but never read back (see §6) |
| activity_events | 0 | **dead table** — its methods are shadowed (see §6) |
| generated_documents | 0 | |
| preferences | 0 | settings defaults only |
| website_registry | 0 | |

## 5. Dependency graph

```
index.html -> main.tsx -> App.tsx -> AppContext.tsx
   -> screens/*.tsx -> lib/api.ts -> lib/api/{client,config,index,endpoints,mockFallback}
   -> lib/mock.ts (empty seam)     lib/router.tsx

browser --HTTP /api--> Vite proxy --> FastAPI :8000
browser --WS   /ws ---> Vite proxy --> FastAPI /ws/system

main.py -> db / models / nlu / orchestrator / security
        -> dynamic import "backend.engines.<name>"
orchestrator -> security.execute_action -> registered engine handlers
doc_gen -> local_ai, web_bridge ; web_bridge -> backend.web_scrapping
```

## 6. Architecture-level defects (each verified from source)

| # | Finding | Evidence | Status |
|---|---|---|---|
| A1 | No desktop wrapper, tray, autostart or sidecar supervision | no `src-tauri/`, `Cargo.toml`, `tauri.conf.json`; `README.md:46-50` and `frontend/src/screens/Settings.tsx:522` claim "Tauri 2 + Rust" | NOT IMPLEMENTED |
| A2 | `SecurityManager` chokepoint is bypassable at REST layer | `main.py:739-743` (`apps_close`), `:670-674` (`files_organize`), `:826-835` (`vision_input`) call `_run_guarded` without `require_confirm=True` although specs are `CONFIRM` (`security.py:126,182,227-238`); `_run_guarded` validates before stripping `_confirmed` (`main.py:623-629`) | BROKEN |
| A3 | Duplicate `Database.record_activity` / `list_activities` | `db.py:336` + `db.py:359` (activity_events) shadowed by `db.py:528` + `db.py:566` (activity_log); last definition wins in Python; `activity_events` has 0 rows | BROKEN |
| A4 | NLU ↔ local AI schema mismatch | `local_ai.generate_action_plan` emits `"action"` (`local_ai.py:150,202`); `HybridNLU.parse` reads `"action_id"` (`nlu.py:88`) → every AI step dropped (live repro: `source=fallback steps=0`) | BROKEN |
| A5 | Orchestrator holds a global lock across blocking I/O | `orchestrator.py:79` lock held through `security.execute_action` at `:133` | PARTIALLY WORKING |
| A6 | Namespace-package layout + absolute imports | no `backend/__init__.py`; requires repo root on `sys.path` | PARTIALLY WORKING |
| A7 | No conversation-history endpoints | no `/api/conversations*` route in `main.py`; `db.get_messages`/`list_conversations` unused | NOT IMPLEMENTED |
| A8 | Settings stored but inert | `offline_only`, `performance_mode`, `voice_enabled`, `voice_mic` appear only in `models.py` and tests; never read at runtime | PARTIALLY WORKING |
| A9 | Undeclared dependencies | `requests` imported by `local_ai.py:17`, `web_bridge.py:14`, `web_scrapping/*`; `send2trash` used by `file_manager.delete_file`; neither in `requirements.txt` | PARTIALLY WORKING |
| A10 | Two parallel frontend API clients | active `lib/api.ts` vs legacy `/v1/*` client (`lib/api/endpoints.ts:72-218`) re-exported by `lib/api/index.ts:21-32`; no backend `/v1/*` routes exist | MOCKED / dead code |
| A11 | Config split across 3 stores | Vite `process.env`, localStorage `vora.*`, SQLite `Settings`; no unifying schema | PARTIALLY WORKING |
| A12 | No lifecycle management | DB created at import, never closed; no WAL; no migrations | NOT IMPLEMENTED |
| A13 | Offline claim contradicted | `index.html:9-11` loads Google Fonts CDN; `offline_only` ignored by `/api/web/*` (`main.py:878-891`) | PARTIALLY WORKING |
| A14 | No frontend tests/lint; no unmocked integration tests | `frontend/package.json` scripts; `backend/tests` mock-heavy | NOT IMPLEMENTED |

## 7. Verdict

The architecture is a coherent two-tier local app: React 18 SPA + FastAPI/SQLite + Windows engine layer, with a central `SecurityManager`. It is **VERIFIED as a structure** and **PARTIALLY WORKING as an integration**: the security chokepoint is bypassable, the activity-log and AI-plan contracts are broken, and the desktop packaging layer does not exist. No architectural rewrite is required; targeted contract fixes are.
