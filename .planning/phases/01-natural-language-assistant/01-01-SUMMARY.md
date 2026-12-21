---
phase: 01-natural-language-assistant
plan: 01
subsystem: cli/nlu
tags: [python, nlu, cli, ollama, regex, pytest]

# Dependency graph
requires: []
provides:
  - "HybridNLU wired into the terminal CLI with explicit-command precedence"
  - "Conversational open/close/list/capability rules and CLI-only pseudo-intents in nlu.py"
  - "Full 18-action allowlisted handler registration in the CLI"
  - "Automatic Ollama chat fallback for general questions without 'ask'"
  - "Regression tests for natural-language CLI routing"
affects: [01-02, 01-03, uat]

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Deterministic-first NLU with pseudo-intents that carry no ActionSpec-backed steps"
    - "Lazy engine imports in CLI handlers via importlib"
    - "Explicit command branches always checked before the NLU/chat fallback"

key-files:
  created:
    - backend/tests/test_cli_natural_language.py
  modified:
    - backend/app/nlu.py
    - backend/cli.py

key-decisions:
  - "CLI constructs HybridNLU(security=self.security, ai_fallback_fn=None): chat text can reach Ollama, but a model can never synthesize a system action in the terminal"
  - "Conversational close and late 'I need X' rules use confidence 0.92 and 0.85 respectively (unspecified by the plan) to rank below explicit intent rules"
  - "Kept the plan's interim posture: _submit_action still auto-approves CONFIRM actions; the interactive approval prompt is delivered by 01-03"

patterns-established:
  - "CLI-only pseudo-intents (capabilities, list_apps, list_running_apps) live in CONVERSATIONAL_INTENTS and are excluded from ALL_INTENTS"
  - "Late guarded 'I need X' rule so real intents (delete/help) fall through to chat"

requirements-completed: [dynamic-command-understanding, hybrid-intelligence, backward-compatibility]

# Metrics
duration: 15min
completed: 2026-12-19
---

# Phase 01 Plan 01: Natural-Language CLI Routing Summary

**HybridNLU wired into the terminal CLI with conversational open/close/list/capability rules, all 18 allowlisted action handlers, and an automatic Ollama chat fallback behind backward-compatible explicit commands**

## Performance

- **Duration:** ~15 min
- **Completed:** 2026-12-19
- **Tasks:** 3
- **Files modified:** 3

## Accomplishments

- `backend/app/nlu.py` now classifies conversational phrasing: "can you open notepad for me?", "I need chrome.", "would you close brave", "what can you do?", "which applications are currently running?", "what applications do I have installed?" - all while preserving every existing rule's semantics.
- `backend/cli.py` builds a `HybridNLU`, registers handlers for all 18 allowlisted action ids (was 3), dispatches NLU plans through the security/orchestrator layer, and routes general questions to the local Ollama adapter.
- Explicit commands still win: every existing branch in `execute` is unchanged, and a single unrecognized token (`not-a-command`) still prints the classic unknown-command message.
- New `backend/tests/test_cli_natural_language.py` (12 tests) covers conversational classification, the "I need ..." guards, capability/list routing, conversational open, chat fallback, explicit-command precedence, and unknown-token backward compatibility.

## Task Commits

Not applicable - the project is not a git repository; no commits were made.

## Files Created/Modified

- `backend/app/nlu.py` - `CONVERSATIONAL_INTENTS`, `_strip_app_filler`, conversational capability/running/installed/close/open rules, late guarded "I need X" rule.
- `backend/cli.py` - `HybridNLU` wiring, `_load_engine` lazy imports, 15 additional action handlers, `capabilities`, `_looks_conversational`, `_handle_chat`, `_report_result`, `_dispatch_plan`, NLU fallback in `execute`, help line.
- `backend/tests/test_cli_natural_language.py` - regression coverage for natural-language CLI routing.

## Decisions Made

- Constructed `HybridNLU(security=self.security, ai_fallback_fn=None)` so the terminal has no AI-to-action path (threat T-01-02).
- Chose confidence 0.92 for conversational close/open and 0.85 for the late bare rule (the plan specified only open = 0.92).
- In `mouse_op`, used `int(params.get("x") or 0)` instead of `int(params.get("x", 0))` so an explicit `None` param cannot raise `TypeError` (same intent as the plan's mapping).

## Deviations from Plan

None - plan executed exactly as written (the two minor choices above are implementation details within the plan's intent, not deviations from its requirements).

## Issues Encountered

- `backend/tests/test_cli.py::test_interactive_open_alias_list_close_and_exit` fails on this machine: the test does not patch app discovery, and real discovery returns applications sorting before "Notepad", so `1. Notepad` is never the first line. This is pre-existing and unrelated to plan 01-01 (the `list applications` path was untouched); it is logged in `deferred-items.md`. All other tests pass.

## Verification Results

- Task 1 probe: all six phrases classify as expected (`open_app`, `open_app`, `close_app`, `capabilities`, `list_running_apps`, `list_apps`); `open notepad` still yields `open_app` with `app_name='notepad'`.
- Task 2 probe: `VoraCLI` constructs `HybridNLU`; `security._handlers` contains all 18 allowlisted action ids.
- `python -m pytest backend/tests/test_cli_natural_language.py -x -q` -> 12 passed.
- `python -m pytest backend/tests/test_cli.py backend/tests/test_core.py -q --deselect backend/tests/test_cli.py::test_interactive_open_alias_list_close_and_exit` -> 25 passed.
- `python -m pytest backend/tests -q --deselect backend/tests/test_cli.py::test_interactive_open_alias_list_close_and_exit` -> 82 passed.

## Known Stubs

None.

## User Setup Required

None - no external service configuration required (Ollama is optional at runtime and degrades gracefully offline).

## Next Phase Readiness

- 01-02 (default-browser canonicalization) can rely on `_strip_app_filler` delivering `my browser` intact.
- 01-03 must add the interactive approval prompt: until it lands, CONFIRM actions (close, rename, move, delete, organize, keyboard, mouse) are still auto-approved by `_submit_action` and must not be manually UAT'd.

## Self-Check: PASSED

- `backend/app/nlu.py` - FOUND
- `backend/cli.py` - FOUND
- `backend/tests/test_cli_natural_language.py` - FOUND
- Commit hashes - N/A (not a git repository)

---
*Phase: 01-natural-language-assistant*
*Completed: 2026-12-19*
