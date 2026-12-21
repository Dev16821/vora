---
phase: 01-natural-language-assistant
plan: 02
subsystem: app-resolution
tags: [python, windows, registry, browser, cli, pytest]
gap_closure: true

# Dependency graph
requires:
  - 01-01
provides:
  - "System default-browser resolver backed by the Windows UrlAssociations UserChoice ProgId"
  - "Generic browser phrase canonicalization (my/default/web/internet browser -> Default Browser)"
  - "CLI resolution path that consults the generic browser mapping before substring matching"
  - "Default-browser process name added to close candidates"
affects: [01-03, uat]

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Guarded module-level winreg import so the engine stays importable off Windows"
    - "Registry-first default-browser discovery with a webbrowser/PATH fallback, never a hard-coded vendor"
    - "Generic-phrase short-circuit before any DB or discovery lookup in the CLI resolver"

key-files:
  created:
    - backend/tests/test_default_browser.py
  modified:
    - backend/engines/app_control.py
    - backend/cli.py

key-decisions:
  - "Default browser is resolved dynamically from HKCU UrlAssociations UserChoice (http then https), falling back to PATH/KNOWN_WINDOWS_PATHS probes - no vendor is hard-coded"
  - "Generic browser check runs before db.find_app and discovery in VoraCLI.resolve_application so browser_broker/browserexport can never make 'browser' ambiguous"
  - "close browser adds the default browser's executable basename to _resolve_running_process candidate names"

patterns-established:
  - "normalize_generic_app_key strips possessive/qualifier prefixes repeatedly (my/the/a/an/default/web/internet) until stable"

requirements-completed: [dynamic-command-understanding, offline-first]

# Metrics
duration: 10min
completed: 2026-12-19
---

# Phase 01 Plan 02: Default-Browser Canonicalization Summary

**Generic browser phrases ('browser', 'my browser', 'default browser', 'web browser') now resolve to the Windows default browser via a registry-backed resolver, and the CLI short-circuits them before substring matching**

## Performance

- **Duration:** ~10 min
- **Completed:** 2026-12-19
- **Tasks:** 3
- **Files modified:** 3

## Accomplishments

- `backend/engines/app_control.py` gained `GENERIC_BROWSER_ALIASES`, `normalize_generic_app_key`, `is_generic_browser_reference`, the registry helpers `_read_default_browser_prog_id` / `_read_prog_id_open_command` / `_extract_executable`, a `_fallback_browser_executable` probe, and the public `resolve_default_browser()`.
- `resolve_application` now returns the default-browser descriptor for generic phrases, and `_resolve_running_process` adds the default browser's process name to its close candidates so `close browser` targets the right process.
- `VoraCLI.resolve_application` consults the generic mapping first, so `browser` is no longer ambiguous from `browser_broker.exe` / `browserexport.exe`.
- Concrete names are untouched: `chrome`, `edge`, etc. still resolve through `KNOWN_APP_ALIASES`/discovery.
- New `backend/tests/test_default_browser.py` (12 tests) covers executable extraction, generic-key normalization, app_control and CLI generic resolution, substring precedence, and running-process candidates.

## Task Commits

Not applicable - the project is not a git repository; no commits were made.

## Files Created/Modified

- `backend/engines/app_control.py` - guarded winreg import, generic browser helpers, registry/fallback discovery, `resolve_default_browser`, wiring in `resolve_application` and `_resolve_running_process`.
- `backend/cli.py` - generic-browser short-circuit at the top of `VoraCLI.resolve_application`.
- `backend/tests/test_default_browser.py` - regression coverage for generic browser resolution.

## Decisions Made

- Registry resolution prefers the `http` scheme then `https`, matching the diagnosis that only `http` had a UserChoice on this machine.
- `_extract_executable` discards registry command arguments entirely and only returns the executable path; `resolve_default_browser` then requires `Path.is_file()` before using it (threat T-02-01).

## Deviations from Plan

None - plan executed exactly as written.

## Issues Encountered

- The known pre-existing environment-dependent failure `backend/tests/test_cli.py::test_interactive_open_alias_list_close_and_exit` still fails (discovered app list ordering puts another app before Notepad); it is unrelated to this plan and was deselected in full-suite runs.

## Verification Results

- Task 1 probe: `normalize_generic_app_key('the default web browser')` -> `browser`; `is_generic_browser_reference('my browser')` True, `('chrome')` False; `resolve_default_browser()` -> `Default Browser C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe`; `resolve_application('my browser')` -> `Default Browser`.
- Task 2 probe: `my browser`, `default browser`, `web browser`, `browser` all return `('Default Browser', None)`.
- `python -m pytest backend/tests/test_default_browser.py -x -q` -> 12 passed.
- `python -m pytest backend/tests/test_cli.py backend/tests/test_core.py -q --deselect backend/tests/test_cli.py::test_interactive_open_alias_list_close_and_exit` -> 25 passed, 1 deselected.
- `python -m pytest backend/tests -q --deselect backend/tests/test_cli.py::test_interactive_open_alias_list_close_and_exit` -> 94 passed, 1 deselected.

## Known Stubs

None.

## User Setup Required

None - the resolver is offline-first and degrades to PATH probes when the registry is unreadable.

## Next Phase Readiness

- 01-03 (interactive approval prompt) can proceed; `close browser` now resolves the default browser process and awaits the confirmation prompt that 01-03 delivers.
- Manual UAT of `launch my browser` / `open browser` / `open chrome` remains for the orchestrator's verification pass.

## Self-Check: PASSED

- `backend/engines/app_control.py` - FOUND (modified)
- `backend/cli.py` - FOUND (modified)
- `backend/tests/test_default_browser.py` - FOUND (created)
- Commit hashes - N/A (not a git repository)

---
*Phase: 01-natural-language-assistant*
*Completed: 2026-12-19*
