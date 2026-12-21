---
phase: 01-natural-language-assistant
plan: 03
subsystem: cli/approval
tags: [python, cli, approval-gate, app-resolution, pytest]
gap_closure: true

# Dependency graph
requires:
  - 01-01
  - 01-02
provides:
  - "Interactive [y/N] approval prompt for every CONFIRM-permission action submitted through the CLI"
  - "Decline path that cancels the action cleanly ('Close cancelled.' / 'Open cancelled.' / 'Action cancelled.')"
  - "EOF and Ctrl-C treated as a decline, never an approval or a traceback"
  - "Close-query filler normalization ('for me', 'please', 'now', leading 'the') and reverse-prefix app matching"
affects: [uat]

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Approval decision read from the injectable input_fn, with EOFError/KeyboardInterrupt coalesced to an empty (decline) answer"
    - "Filler-word normalization loop that strips until stable, before alias validation and generic-browser canonicalization"
    - "Reverse-prefix match guarded by a 4-character minimum name length to preserve ambiguity handling for short names"

key-files:
  created: []
  modified:
    - backend/cli.py
    - backend/tests/test_cli.py

key-decisions:
  - "Only 'y'/'yes' (case-insensitive) approve; empty answer, any other text, EOF, and Ctrl-C all decline"
  - "Cancelled submissions return {'ok': False, 'cancelled': True, 'message': 'Action cancelled.'} so open/close callers can print their specific cancel line while the generic _dispatch_plan path reuses _report_result"
  - "_normalize_app_query intentionally does not strip 'my' so plan 01-02's generic-browser canonicalization still sees 'my browser'"

requirements-completed: [execution-safety, backward-compatibility]

# Metrics
duration: 8min
completed: 2026-12-19
---

# Phase 01 Plan 03: Close Confirmation and Query Normalization Summary

**CLI now prompts `[y/N]` before every CONFIRM action (with EOF/Ctrl-C as decline), and `close brave for me` / `brave browser` / `the brave` all resolve to Brave through filler normalization plus reverse-prefix matching**

## Performance

- **Duration:** ~8 min
- **Completed:** 2026-12-19
- **Tasks:** 3
- **Files modified:** 2

## Accomplishments

- `VoraCLI._submit_action` no longer auto-approves: when the orchestrator pauses with `AWAITING_APPROVAL`, it renders `_approval_prompt` from the `ApprovalRequest` (`"{description} ({k=v, ...}). Approve? [y/N] "`) and reads the answer through `input_fn`. `EOFError`/`KeyboardInterrupt` become an empty answer, so piped or aborted input can never execute a destructive action.
- A decline calls `orchestrator.approve_task(approved=False, reason="Cancelled by user")` and returns a `cancelled` result; `close_application` prints `Close cancelled.`, `open_application` prints `Open cancelled.`, and the generic `_dispatch_plan` path prints `Action cancelled.` via `_report_result`. Approved actions keep the existing failure path (a failed step still raises `RuntimeError`).
- `VoraCLI._normalize_app_query` strips surrounding quotes, repeatedly removes trailing `for me` / `please` / `now`, and removes one leading `the ` before alias validation and the generic-browser check; it deliberately leaves `my` for the 01-02 browser canonicalization.
- `resolve_application` gained a reverse-prefix match (`key.startswith(name)` for names of 4+ characters) after the existing substring branch, so `brave browser` matches `Brave` while `alpha` stays ambiguous between Alpha Editor and Alpha Viewer.
- `backend/tests/test_cli.py`: `_sequence_input` now accepts an optional `prompts` capture list; the interactive test answers the close prompt and asserts a `[y/N]` prompt was shown; three new tests cover decline (handler must not run), filler-word close with prompt capture, and prompt details (`close_app`, `app_name=Notepad`, `Approve? [y/N]`).

## Task Commits

Not applicable - the project is not a git repository; no commits were made.

## Files Created/Modified

- `backend/cli.py` - `ApprovalRequest` import, prompted approval + decline path in `_submit_action`, `_approval_prompt`, cancel handling in `open_application`/`close_application`, `_normalize_app_query`, reverse-prefix match in `resolve_application`.
- `backend/tests/test_cli.py` - prompt-capturing `_sequence_input`, confirmation answer in the interactive test, and the three new close-flow tests.

## Decisions Made

- Any answer other than `y`/`yes` (including empty, EOF, Ctrl-C) declines - the safe default for a destructive gate.
- `_normalize_app_query` runs at the top of `resolve_application` so every caller (explicit `close`/`open`, NLU dispatch, generic browser check) benefits from the same normalization.

## Deviations from Plan

None - plan executed exactly as written.

## Issues Encountered

- The known pre-existing environment-dependent failure `backend/tests/test_cli.py::test_interactive_open_alias_list_close_and_exit` still fails on the `1. Notepad` assertion: the test does not patch app discovery and this machine discovers many applications sorting before Notepad. The close confirmation flow inside that test succeeds (`Notepad closed successfully.`), so it is unrelated to this plan. It was deselected in suite runs, as before.

## Verification Results

- Task 1 probe (decline, handler replaced with an AssertionError raiser): output `'Close cancelled.\n'` - handler never ran.
- EOF probe (`input_fn` raises `EOFError`): output `'Close cancelled.\n'` - no traceback, no execution (T-03-03).
- Task 2 probe: `resolve_application('brave for me')`, `('brave browser')`, `('the brave')` all -> `('Brave', None)`.
- `python -m pytest backend/tests/test_cli.py -q --deselect backend/tests/test_cli.py::test_interactive_open_alias_list_close_and_exit` -> 5 passed, 1 deselected.
- `python -m pytest backend/tests -q --deselect backend/tests/test_cli.py::test_interactive_open_alias_list_close_and_exit` -> 97 passed, 1 deselected.

## Known Stubs

None.

## Threat Flags

None - no new trust boundary was introduced beyond the plan's threat model; the approval gate, normalization, and EOF handling implement T-03-01..T-03-03.

## Next Phase Readiness

- UAT gap 5 (close with confirmation and resolution) is code-complete; manual UAT of `close notepad` (answer `n` then `y`) and `close notepad for me` remains for the orchestrator's verification pass.
- All CONFIRM actions (close, rename, move, delete, organize, keyboard, mouse) now share the same prompt because the gate lives in `_submit_action`.

## Self-Check: PASSED

- `backend/cli.py` - FOUND (modified)
- `backend/tests/test_cli.py` - FOUND (modified)
- Commit hashes - N/A (not a git repository)

---
*Phase: 01-natural-language-assistant*
*Completed: 2026-12-19*
