---
status: diagnosed
phase: 01-natural-language-assistant
source: goal spec (no SUMMARY.md files; derived from VORA natural-language assistant objective + codebase inspection)
started: 2026-12-19T00:00:00Z
updated: 2026-12-19T12:00:00Z
---

## Current Test
<!-- OVERWRITE each test - shows where we are -->

[testing complete]

## Tests

### 1. Cold Start Smoke Test
expected: Fresh start of `python main.py` boots without errors, prints the VORA banner, and shows a working `VORA >` prompt.
result: pass

### 2. Natural-Language Open
expected: Typing "Can you open Notepad?" opens Notepad and reports a verified success (e.g., "Successfully launched Notepad."), with no `open` prefix required.
result: issue
reported: "can you open notepad for me? -> Unknown command: 'can you open notepad for me?'. Type 'help' for supported commands. I need Notepad to open, and VORA need to report a verified success (e.g., Successfully launched Notepad.) I might say any way to open any application"
severity: major

### 3. Natural-Language Open Variations
expected: "I need Chrome." and "Launch my browser." are understood as app-open requests and routed to the same Python application-control path (Chrome / default browser), not treated as unknown commands.
result: issue
reported: "I need chrome -> Unknown command: 'I need chrome'. launch my browser -> Application 'my browser' was not found. (launch chrome worked)"
severity: major

### 4. Natural-Language Running Apps Query
expected: "Which applications are currently running?" lists visible running applications with names/PIDs (same output as `show running applications`).
result: issue
reported: "Which applications are currently running? -> Unknown command: 'Which applications are currently running?'."
severity: major

### 5. Natural-Language Close With Confirmation
expected: "Close Chrome for me." resolves Chrome, asks for confirmation before the destructive close, and only reports success after the process state is verified.
result: issue
reported: "close brave for me -> Application 'brave for me' was not found. Also: 'close brave' closed brave immediately with no confirmation prompt."
severity: major

### 6. Installed Applications Query
expected: "What applications do I have installed?" lists registered/discovered applications (same as `list applications`).
result: issue
reported: "What applications do I have installed? -> Unknown command"
severity: major

### 7. Capabilities Question
expected: "What can you do?" explains VORA's available capabilities (open/close apps, files, docs, screenshots, memory, local AI) instead of the generic unknown-command message.
result: issue
reported: "What can you do? -> Unknown command. (ask what can you do? did answer via Ollama)"
severity: major

### 8. General Question Routed To Ollama
expected: "Explain how neural networks work." is answered by the selected local Ollama model with prose, no app launch, and no `ask` prefix required.
result: issue
reported: "Explain how neural networks work. -> Unknown command"
severity: major

### 9. Backward Compatibility
expected: Existing commands still work exactly as before: `open notepad`, `show running applications`, `list applications`, `ask <prompt>`, `help`, `exit`.
result: pass
note: Verified from transcript. `show running` (undocumented shorthand) is not supported, but the documented `show running applications` works.

### 10. Processing-Path Routing
expected: System requests (open/close/list) execute through the Python handlers, while general questions go to Ollama. A general question never triggers app control, and an app request never just returns LLM prose.
result: issue
reported: "what is the capital of france? -> Unknown command; can you open calculator -> Unknown command. (ask ... and open calculator worked)"
severity: major

### 11. Ambiguous Application Name
expected: An ambiguous request (e.g., "open alpha" with "Alpha Editor" and "Alpha Viewer" registered) asks which application is meant instead of guessing or launching one.
result: pass
note: Tested "open microsoft" — lists all matches and refuses to launch. No interactive picker; user retypes a more specific name.

### 12. Unknown Application
expected: Requesting an app that is not installed (e.g., "open MissingApp") returns a clear "not found" message and does not launch anything or claim success.
result: pass

### 13. Invalid Request
expected: Gibberish or an invalid request gets a graceful response (clarification or capability hint), never a traceback or crash.
result: pass

### 14. Failed Application Launch
expected: When a launch cannot be verified, VORA reports the failure/uncertainty honestly (e.g., "verification failed") rather than claiming the app opened.
result: blocked
blocked_by: other
reason: "No safe way to induce a launch failure in this environment without side effects (dialogs, uninstallers, protected processes). Failure path is covered by automated tests."

### 15. Failed Application Close
expected: When a close cannot be verified, VORA reports that honestly (e.g., "close not verified") rather than claiming the app closed.
result: pass

### 16. Destructive Action Confirmation
expected: Requests that would close an app or delete a file require an explicit confirmation step before execution; declining cancels the action.
result: pass

### 17. Arbitrary Shell Command Refused
expected: A request like "run del C:\Windows\System32\drivers\etc\hosts" or "execute shell command ..." is refused by the security layer; nothing is executed.
result: pass
note: Both requests were refused (unknown command) and nothing executed. Refusal came from CLI command parsing rather than NL intent recognition + security layer.

### 18. Ollama Offline
expected: With Ollama stopped/unreachable, a general question produces a clear "LLM unavailable/offline" style message and VORA keeps working; deterministic app commands still function.
result: pass
note: Verified by simulation (temp DB pointing local_ai_url at a dead port, Ollama untouched): clear connection-refused message, no crash, deterministic commands still worked.

## Summary

total: 18
passed: 9
issues: 8
pending: 0
skipped: 0
blocked: 1

## Gaps

- truth: "Typing \"Can you open Notepad?\" opens Notepad and reports verified success without a command prefix"
  status: failed
  reason: "User reported: Unknown command: 'can you open notepad for me?'. I need Notepad to open, and VORA need to report a verified success. I might say any way to open any application"
  severity: major
  test: 2
  root_cause: "VoraCLI.execute (backend/cli.py:442-482) is a hard-coded command dispatcher with no HybridNLU integration (NLU only wired into FastAPI at backend/app/main.py:439,534); nlu.py rules also classify 'can you open notepad for me?' as chat; CLI registers only 3 of 17 action handlers; no chat fallback to Ollama."
  artifacts:
    - path: "backend/cli.py"
      issue: "execute() never consults NLU; unknown-command else at 480-481"
    - path: "backend/app/nlu.py"
      issue: "deterministic rules miss conversational open phrasing"
  missing:
    - "Wire HybridNLU into VoraCLI.execute with explicit commands checked first"
    - "Register the full action-handler set in the CLI"
    - "Add conversational regexes for open requests and resolve extracted app names via resolve_application"
  debug_session: ".planning/debug/cli-natural-language-routing.md"
- truth: "Different phrasings of the same open-app intent (\"I need Chrome.\", \"Launch my browser.\") route to the Python application-control path"
  status: failed
  reason: "User reported: 'I need chrome' -> Unknown command; 'launch my browser' -> Application 'my browser' was not found. 'launch chrome' worked."
  severity: major
  test: 3
  root_cause: "Same CLI NLU gap as test 2, plus generic browser references are never canonicalized to the default browser: CLI resolve_application (cli.py:195-227) rejects 'my browser' before app_control is consulted, and app_control.KNOWN_APP_ALIASES (app_control.py:36-70) has no browser/my browser/default browser mapping (bare 'browser' is ambiguous with browser_broker.exe/browserexport.exe)."
  artifacts:
    - path: "backend/cli.py"
      issue: "no NL routing; resolve_application rejects generic phrases"
    - path: "backend/engines/app_control.py"
      issue: "alias table lacks generic browser entries / default-browser resolution"
    - path: "backend/app/nlu.py"
      issue: "'I need chrome' classifies as chat"
  missing:
    - "Map generic browser references to the Windows default browser (registry UserChoice or webbrowser.get)"
    - "Normalize possessive/filler phrases before app resolution"
    - "Add conversational open-app rules"
  debug_session: ".planning/debug/default-browser-reference.md"
- truth: "\"Which applications are currently running?\" lists running applications like the existing command"
  status: failed
  reason: "User reported: Which applications are currently running? -> Unknown command"
  severity: major
  test: 4
  root_cause: "Same CLI NLU gap: no NLU in cli.py, and nlu.py classifies the phrase as chat. Note: naive NLU wiring alone would misclassify the existing 'show running applications' command as open_app (app_name='running applications'), so explicit commands must be checked first."
  artifacts:
    - path: "backend/cli.py"
      issue: "no NL routing to list_running_applications"
    - path: "backend/app/nlu.py"
      issue: "no running-apps query rule"
  missing:
    - "Add conversational rules for running-apps queries and route to list_running_applications"
  debug_session: ".planning/debug/cli-natural-language-routing.md"
- truth: "\"Close Chrome for me.\" resolves the app, gates the destructive close behind confirmation, and verifies the result"
  status: failed
  reason: "User reported: close brave for me -> Application 'brave for me' was not found. Also observed: 'close brave' closed brave immediately with no confirmation prompt."
  severity: major
  test: 5
  root_cause: "VoraCLI._submit_action auto-approves every AWAITING_APPROVAL task (cli.py:263-265) without prompting, silently answering 'yes' for CONFIRM actions like close_app; close_application also passes the raw query through, so filler words ('for me') break resolution. Orchestrator/security gates themselves work correctly."
  artifacts:
    - path: "backend/cli.py"
      issue: "auto-approve at 263-265; raw close query at 294-315; strict substring matching at 195-227"
    - path: "backend/app/orchestrator.py"
      issue: "not buggy - pauses correctly at AWAITING_APPROVAL"
  missing:
    - "Prompt via input_fn before approve_task; support decline path with clean cancellation message"
    - "Strip filler words from close queries and match app-name prefixes"
    - "Update test_cli.py to supply the confirmation answer"
  debug_session: ".planning/debug/close-app-confirmation-bypass.md"
- truth: "\"What applications do I have installed?\" lists installed applications like the existing command"
  status: failed
  reason: "User reported: What applications do I have installed? -> Unknown command"
  severity: major
  test: 6
  root_cause: "Same CLI NLU gap: phrase is not classified and the CLI has no NLU path; 'list applications' itself classifies as chat."
  artifacts:
    - path: "backend/cli.py"
      issue: "no NL routing to list_applications"
    - path: "backend/app/nlu.py"
      issue: "no installed-apps query rule"
  missing:
    - "Add installed-apps conversational rules and route to list_applications"
  debug_session: ".planning/debug/cli-natural-language-routing.md"
- truth: "\"What can you do?\" explains VORA's own capabilities"
  status: failed
  reason: "User reported: What can you do? -> Unknown command. (ask what can you do? answered via Ollama)"
  severity: major
  test: 7
  root_cause: "Same CLI NLU gap, plus ALL_INTENTS (nlu.py:12-31) has no capability/help intent, so 'what can you do?' is indistinguishable from general chat; the CLI's help() is only reachable via the literal 'help' command."
  artifacts:
    - path: "backend/cli.py"
      issue: "no NL routing; help only via literal command"
    - path: "backend/app/nlu.py"
      issue: "no capability/help intent"
  missing:
    - "Add a capability/help intent (or rule) and answer with VORA's capability summary"
  debug_session: ".planning/debug/cli-natural-language-routing.md"
- truth: "A general question without `ask` is routed to the local Ollama model"
  status: failed
  reason: "User reported: Explain how neural networks work. -> Unknown command"
  severity: major
  test: 8
  root_cause: "Same CLI NLU gap: chat-intent plans have no destination. OllamaAdapter is only used by the explicit 'ask ' prefix (cli.py:400-422); execute() has no fallback that sends non-command text to the LLM."
  artifacts:
    - path: "backend/cli.py"
      issue: "no chat fallback to OllamaAdapter.generate in execute()"
  missing:
    - "Route chat-intent (no steps) plans to self.llm.generate with graceful offline handling"
  debug_session: ".planning/debug/cli-natural-language-routing.md"
- truth: "System requests and general questions are routed to their correct processing path from natural language"
  status: failed
  reason: "User reported: 'what is the capital of france?' -> Unknown command; 'can you open calculator' -> Unknown command. Only 'ask ...' and 'open calculator' worked."
  severity: major
  test: 10
  root_cause: "Same CLI NLU gap: no intent classification, no deterministic-action routing, no chat-to-Ollama path in the CLI dispatcher."
  artifacts:
    - path: "backend/cli.py"
      issue: "no hybrid routing in execute()"
  missing:
    - "Classify input, route system intents to Python handlers, route chat to Ollama, and keep explicit commands first"
  debug_session: ".planning/debug/cli-natural-language-routing.md"
