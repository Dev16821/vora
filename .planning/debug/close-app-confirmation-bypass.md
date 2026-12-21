---
status: diagnosed
trigger: "close-app-confirmation-bypass"
created: 2026-12-19T00:00:00Z
updated: 2026-12-19T00:00:00Z
---

## Current Focus
<!-- OVERWRITE on each update - reflects NOW -->

hypothesis: "CONFIRMED: The CLI's _submit_action auto-approves CONFIRM actions by calling orchestrator.approve_task(approved=True) whenever the task pauses at AWAITING_APPROVAL, so close_app (CONFIRM) executes without any user prompt."
test: "Runtime probe with stubbed close_app handler and an input_fn that raises if called: close_application('notepad') executed the handler and never consumed a prompt."
expecting: "CONFIRMED - no prompt consumed, handler executed."
next_action: "Return ROOT CAUSE FOUND report (diagnose-only mode)."

## Symptoms
<!-- Written during gathering, then IMMUTABLE -->

expected: Before closing an app, VORA asks the user to confirm; declining cancels the close.
actual: `close brave` and `close notepad` closed the apps immediately with no prompt.
errors: None.
reproduction: In `python main.py`, open an app then `close <app>`.
started: Discovered during UAT.

## Eliminated
<!-- APPEND only - prevents re-investigating -->

- hypothesis: "Orchestrator's approval gate does not trigger for close_app (e.g. permission not propagated to the task step)"
  evidence: "close_app is registered with PermissionLevel.CONFIRM (security.py:123-130); _submit_action copies spec.permission onto the ActionStep (cli.py:258); run_until_pause_or_done sets AWAITING_APPROVAL when step.permission == CONFIRM (orchestrator.py:104-120). The gate DOES pause."
  timestamp: 2026-12-19

- hypothesis: "close_application itself contains a hidden confirmation/skip flag"
  evidence: "close_application (cli.py:294-315) has no prompt and passes no 'confirmed' flag; app_control.close_application's 'confirmed' param only guards force=True (app_control.py:919-923). The graceful path runs unconditionally once submitted."
  timestamp: 2026-12-19

## Evidence
<!-- APPEND only - facts discovered -->

- timestamp: 2026-12-19
  checked: backend/app/security.py action registry
  found: close_app ActionSpec has permission=PermissionLevel.CONFIRM (security.py:123-130). open_app is SAFE.
  implication: Orchestrator's approval gate should pause close_app.

- timestamp: 2026-12-19
  checked: backend/app/orchestrator.py run_until_pause_or_done
  found: needs_approval = step.permission == PermissionLevel.CONFIRM; if so sets task.status=AWAITING_APPROVAL and returns before executing (orchestrator.py:104-120). approve_task(approved=True) resumes with skip_approval_for_current=True (orchestrator.py:171-187).
  implication: The gate exists and works in the orchestrator; bypass must be in the caller.

- timestamp: 2026-12-19
  checked: backend/cli.py _submit_action
  found: After submit_plan(auto_run=True), if task.status == TaskState.AWAITING_APPROVAL it calls self.orchestrator.approve_task(task.task_id, approved=True) with no prompt (cli.py:263-265).
  implication: Every CONFIRM action submitted through the CLI (close_app, rename_file, move_file, delete_file, organize_files, keyboard_op, mouse_op) is auto-approved instantly. ROOT CAUSE.

- timestamp: 2026-12-19
  checked: backend/cli.py close_application
  found: Parses trailing PID via re.search(r"\s+(\d+)$", query.strip()), then resolve_application(app_query) (cli.py:294-307). No confirmation prompt anywhere in the method.
  implication: No interactive confirm step exists for close.

- timestamp: 2026-12-19
  checked: all approve_task call sites (grep)
  found: Only CLI auto-approve is cli.py:264-265. The HTTP API exposes a real approval endpoint (main.py:609-611) and returns requires_approval (main.py:590). Tests test_core.py exercise approve/reject explicitly.
  implication: The CLI is the only place the gate is bypassed.

- timestamp: 2026-12-19
  checked: backend/tests/test_cli.py
  found: Input sequence is ["open np", "list applications", "show running applications", "close notepad", "exit"] with no confirmation answer, and asserts "Notepad closed successfully." (test_cli.py:33-35, 80).
  implication: The bypass is baked into the existing test; a real prompt would consume "exit" and the test would need updating.

- timestamp: 2026-12-19
  checked: runtime probe (stubbed close_app handler, input_fn raises on any prompt)
  found: close_application('notepad') printed "Notepad closed successfully." and executed the handler with {'app_name': 'Notepad'} without consuming any prompt.
  implication: Direct runtime confirmation of the auto-approval bypass.

- timestamp: 2026-12-19
  checked: resolve_application matching logic (cli.py:195-227) and validate_application_alias (app_control.py:163-175)
  found: validate_application_alias only strips/validates chars. Matching is exact (db.find_app name/alias) then substring check `key in name.casefold()` (cli.py:218-221). Probe: resolve('brave')=('Brave', None), resolve('brave browser')=('Brave', None), resolve('brave for me')=(None, "Application 'brave for me' was not found.").
  implication: Trailing filler words ("for me") are never stripped, and the substring test asks whether the whole query is inside the app name - false for 'brave for me' in 'brave'. The 'close ' prefix routes the raw remainder directly to close_application (cli.py:477-479), so no NLU cleanup happens.

## Resolution
<!-- OVERWRITE as understanding evolves -->

root_cause: "VoraCLI._submit_action (backend/cli.py:263-265) unconditionally approves CONFIRM-permission tasks: after the orchestrator pauses with TaskState.AWAITING_APPROVAL, it calls approve_task(task_id, approved=True) without consulting the user. The orchestrator gate is correct (close_app is CONFIRM and pauses), but the CLI silently approves, so close_app executes immediately. Secondary: close_application passes the raw remainder ('brave for me') to resolve_application, which does no filler-word stripping and only checks whether the whole query is a substring of an app name, so the natural-language variant fails to resolve."
fix: "Not implemented (diagnose-only). Correct flow: in _submit_action, when task.status == AWAITING_APPROVAL, prompt via self.input_fn (e.g. 'Close Notepad? [y/N]') using task.pending_approval.description/params; on yes call approve_task(approved=True), on no call approve_task(approved=False, reason='Cancelled by user') and handle the CANCELLED task without raising a scary 'Failed to close' error. Because this sits in _submit_action, it covers all CONFIRM actions. Optionally improve resolve_application by stripping trailing filler words or matching an app name as a prefix of the query. Update test_cli.py to answer the prompt."
verification: "Runtime probe confirmed close executes with no prompt consumed; probe confirmed 'brave' resolves but 'brave for me' does not."
files_changed: []
