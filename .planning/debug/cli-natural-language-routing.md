---
status: diagnosed
trigger: "cli-natural-language-routing"
created: 2026-12-19T00:00:00Z
updated: 2026-12-19T00:00:00Z
---

## Current Focus

hypothesis: "VoraCLI.execute never consults HybridNLU; it only matches hard-coded command prefixes, so natural-language requests fall through to the 'Unknown command' branch. Even if HybridNLU were wired in, its deterministic rules do not match the conversational phrasings, and the CLI has no chat fallback."
test: "grep for HybridNLU usage in cli.py; run HybridNLU.parse on each failing phrase"
expecting: "no NLU in cli.py; parse() returns intent=chat for every conversational phrase"
next_action: "None - root cause confirmed; diagnose-only mode"

## Symptoms

expected: Natural-language requests are understood and routed (system actions via Python handlers, general questions via Ollama).
actual: All natural-language requests print "Unknown command: '...'. Type 'help' for supported commands."
errors: None (no traceback; just the unknown-command message)
reproduction: Start `python main.py` in the project root and type any natural-language request.
started: Discovered during UAT of the natural-language assistant goal.

## Eliminated

## Evidence

- timestamp: 2026-12-19T00:00:00Z
  checked: backend/cli.py imports (lines 1-18) and VoraCLI.execute (lines 442-482)
  found: "cli.py imports Database, models, TaskOrchestrator, SecurityManager, app_control, web_bridge, OllamaAdapter. It does NOT import HybridNLU. execute() is a chain of string-prefix/equality checks ending in an else that prints 'Unknown command'."
  implication: "No NLU is wired into the CLI at all; natural language can never be classified."

- timestamp: 2026-12-19T00:00:00Z
  checked: grep for 'HybridNLU|nlu' across backend/**/*.py
  found: "Matches only in backend/app/nlu.py, backend/tests/test_core.py, and backend/app/main.py (import line 45, instantiated line 439, used line 534). No match in backend/cli.py."
  implication: "HybridNLU is wired into the FastAPI backend only; the CLI never constructs or calls it."

- timestamp: 2026-12-19T00:00:00Z
  checked: "HybridNLU(SecurityManager()).parse(phrase, use_ai_fallback=False) on each failing phrase"
  found: "'can you open notepad for me?', 'I need chrome', 'which applications are currently running?', 'what applications do I have installed?', 'what can you do?', 'explain how neural networks work.', 'can you open calculator' ALL return intent=chat, confidence=0.3, source=fallback, steps=[]. Controls: 'open notepad' -> open_app; 'show running applications' -> open_app (app_name='running applications'!); 'list applications' -> chat."
  implication: "Wiring HybridNLU in as-is would not fix the reported phrases: none match the deterministic regexes. Worse, it would misroute existing CLI commands ('show running applications' becomes open_app). Conversational phrasing needs expanded rules and/or the ai_fallback_fn, plus the CLI's explicit commands must take precedence."

- timestamp: 2026-12-19T00:00:00Z
  checked: "VoraCLI handler registration (_register_handlers, lines 49-151) and chat fallback (ask_llm, lines 400-422)"
  found: "CLI registers only open_app, close_app, scrape_web handlers with SecurityManager. OllamaAdapter is available as self.llm but is only invoked by the explicit 'ask ' prefix; there is no automatic chat fallback. No method submits an arbitrary ActionPlan from NLU (only _submit_action builds single-step plans)."
  implication: "Even with NLU wired in, steps for open_file/search_files/screenshot/keyboard/mouse/memory/etc. would fail for lack of handlers, and intent=chat would not reach Ollama. General-question routing to self.llm.generate is missing."

## Resolution

root_cause: "VoraCLI.execute (backend/cli.py:442-482) is a hard-coded command dispatcher with no NLU integration: HybridNLU is never imported or called in cli.py (it is only wired in backend/app/main.py:439,534). Additionally the HybridNLU deterministic rules do not classify the conversational phrasings (all fall to intent=chat), the CLI registers handlers for only open_app/close_app/scrape_web, and there is no automatic chat fallback to OllamaAdapter.generate."
fix:
verification:
files_changed: []
