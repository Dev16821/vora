---
status: diagnosed
trigger: "default-browser-reference"
created: 2026-12-19T00:00:00Z
updated: 2026-12-19T00:00:00Z
---

## Current Focus
<!-- OVERWRITE on each update - reflects NOW -->

hypothesis: "Generic browser references ('my browser', 'browser', 'default browser', 'web browser') are never canonicalized to the system default browser. KNOWN_APP_ALIASES only maps concrete browser product names, no code queries the Windows default-browser association, and the CLI's own resolver rejects 'my browser' before app_control is ever consulted."

test: "Reproduced via VoraCLI.resolve_application and app_control.resolve_application for each phrase; inspected KNOWN_APP_ALIASES, discovery output, NLU parse, and grep for browser/default-browser handling."

expecting: "Confirmed: all generic phrases fail; concrete product names resolve; no default-browser lookup exists anywhere."

next_action: "Diagnose-only task complete. Suggested fix: canonicalize generic browser references in app_control (registry UserChoice ProgId -> open command, fallback webbrowser.get()) and make CLI.resolve_application consult that mapping (or fall back to app_control.resolve_application) before its substring matcher."

## Symptoms
<!-- Written during gathering, then IMMUTABLE -->

expected: Saying "launch my browser" (or "open my browser") resolves to the default browser (Chrome here) and launches it with verified success.
actual: "Application 'my browser' was not found."
errors: None.
reproduction: In `python main.py`: type `launch my browser`.
started: Discovered during UAT.

## Eliminated
<!-- APPEND only - prevents re-investigating -->

- hypothesis: "nlu.py fails to recognize 'launch my browser' as an open-app intent."
  evidence: "HybridNLU().parse('launch my browser') -> intent=open_app, step params {'app_name': 'my browser'}; 'open my browser' and 'open browser' likewise. NLU classification is correct; the failure is downstream in application resolution."
  timestamp: 2026-12-19T00:00:00Z

- hypothesis: "Chrome is not registered, so the name cannot be matched."
  evidence: "Discovery finds 'Chrome' (aliases chrome, chrome.exe) and 'Google Chrome' (aliases chrome, chrome.exe, google chrome) pointing at C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe; 'chrome' resolves to 'Chrome' in the CLI."
  timestamp: 2026-12-19T00:00:00Z

## Evidence
<!-- APPEND only - facts discovered -->

- timestamp: 2026-12-19T00:00:00Z
  checked: "backend/cli.py:195-227 (VoraCLI.resolve_application) and backend/cli.py:442-482 (execute)"
  found: "execute() strips only the 'open '/'launch ' prefix (lines 474-476). resolve_application() then validates the raw remainder, tries db.find_app (exact name/alias), then scans the combined app list matching name==key, key in aliases, or key in name.casefold() (lines 213-221), and otherwise returns \"Application '{cleaned}' was not found.\" (line 227). It never consults app_control.KNOWN_APP_ALIASES and never calls app_control.resolve_application."
  implication: "The CLI path errors before app_control's alias logic is reached; 'my browser' has no exact registry entry and is not a substring of any display name."

- timestamp: 2026-12-19T00:00:00Z
  checked: "Reproduction with VoraCLI(db=Database(':memory:')).resolve_application()"
  found: "'my browser' -> (None, \"Application 'my browser' was not found.\"); 'browser' -> (None, \"Ambiguous application name 'browser'. Matches: browser_broker, browserexport\"); 'default browser' -> not found; 'web browser' -> not found; 'chrome' -> ('Chrome', None); 'google chrome' -> ('Google Chrome', None)."
  implication: "Even the bare word 'browser' cannot be used: PATH discovery registers C:\\WINDOWS\\system32\\browser_broker.exe and browserexport.exe, and the CLI's substring matcher treats them as candidates."

- timestamp: 2026-12-19T00:00:00Z
  checked: "backend/engines/app_control.py:36-70 (KNOWN_APP_ALIASES) and 488-625 (resolve_application)"
  found: "Alias table contains concrete products only: edge, microsoft edge, chrome, google chrome, firefox. There is no 'browser', 'my browser', 'default browser' or 'web browser' key, and no normalization of possessives like 'my'. resolve_application('my browser') falls through candidates ['my browser.exe', 'my browser'], registry App Paths, Start Menu, UWP, and exact discovery matches, then raises FileNotFoundError."
  implication: "app_control itself has no notion of a generic/default browser; a fix limited to this table would still need default-browser resolution and CLI reachability."

- timestamp: 2026-12-19T00:00:00Z
  checked: "grep for 'default browser'/'browser' across backend/**/*.py and docs"
  found: "Only webbridge.open_url (backend/engines/web_bridge.py:29-35) uses webbrowser.open for a URL; security.py:199 describes that action. No code reads the Windows default-browser association or maps a generic browser word to an app."
  implication: "The capability exists for URLs but is not exposed to app-launch resolution."

- timestamp: 2026-12-19T00:00:00Z
  checked: "Windows default-browser association and webbrowser.get() on this machine"
  found: "HKCU\\...\\UrlAssociations\\http\\UserChoice ProgId = MSEdgeHTM (Edge); https key absent; webbrowser.get() -> WindowsDefault."
  implication: "A correct fix must resolve the default browser dynamically rather than hard-coding Chrome; the user's Chrome expectation and the registry's Edge association can diverge."

- timestamp: 2026-12-19T00:00:00Z
  checked: "backend/app/main.py:74-112 (_handle_open_app, API path) and backend/app/db.py:422-437 (find_app)"
  found: "The API path also resolves via db.find_app + app_control.open_application; find_app only matches exact display name or exact alias equality. Discovery sync registers ':browser' only if some app provides it as an alias (none do)."
  implication: "The same gap affects both CLI and API launch paths; the CLI has an additional pre-resolution gate."

## Resolution
<!-- OVERWRITE as understanding evolves -->

root_cause: "There is no canonicalization of generic browser references to the system default browser. KNOWN_APP_ALIASES (backend/engines/app_control.py:36-70) maps only concrete browser products (chrome/edge/firefox) and nothing queries the Windows default-browser association. In the CLI path, VoraCLI.resolve_application (backend/cli.py:195-227) rejects 'my browser' as not found before app_control is consulted, and the bare word 'browser' is made ambiguous by unrelated PATH executables (browser_broker.exe, browserexport.exe) via substring matching. NLU parsing is correct (open_app, app_name='my browser'), so the defect is purely in application resolution."

fix: "Not applied (diagnose-only). Suggested: in app_control add a default-browser resolver (registry HKCU\\Software\\Microsoft\\Windows\\Shell\\Associations\\UrlAssociations\\http\\UserChoice ProgId -> shell\\open\\command, fallback webbrowser.get()) and map generic aliases ('browser', 'my browser', 'default browser', 'web browser') to it, normalizing possessives; then have VoraCLI.resolve_application consult that mapping (or fall back to app_control.resolve_application) before its substring matcher so system executables cannot make 'browser' ambiguous."

verification: "Reproduced failure for all four generic phrases; concrete product names resolve; NLU parse confirmed correct; no default-browser code exists (grep). No fix applied to verify."

files_changed: []
