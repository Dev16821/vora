# Phase 03 Plan: Reusable Computer Use Engine

## Objective

Give VORA a controlled, reusable computer-use layer for real Windows applications:
perceive the desktop, discover UI elements semantically, interact safely, verify
results, and drive an end-to-end WhatsApp flow with a preview and explicit approval
before sending. No WhatsApp-specific engine; WhatsApp is the first application
profile.

## Repository audit

| Capability | Existing state | Reuse / gap |
|---|---|---|
| Screenshots | `desktop_vision.capture_screenshot` (Pillow/mss), `/api/vision/screenshot` | Reuse |
| Active window / window list | `desktop_vision.active_window`, `list_windows`, `/api/vision/*` | Reuse |
| UI element inspection | `desktop_vision.inspect_ui_elements` (uiautomation if installed, else Win32 child windows) | Reuse, needs a UIA backend |
| Mouse/keyboard | `input_control` (SendInput, SetCursorPos, emergency-stop checks), `/api/vision/input`, allowlisted `keyboard_op`/`mouse_op` (CONFIRM) | Reuse; add user-input yield |
| Orchestration / approvals | `TaskOrchestrator`, `SecurityManager`, `/api/tasks/*` | Reuse |
| Intent recognition | `HybridNLU` (18 intents), Ollama fallback | Extend with computer-use intent |
| Activity log / SQLite | `activity_log`, `website_registry`, `task_history` | Reuse |
| Floating desktop UI | `desktop/` bar + panel, approvals wired | Reuse |
| Rust scraping | `vora-scrape` | Untouched |
| Tests | 127 backend + 49 desktop | Keep green; add new tests |

**Environment facts:** WhatsApp Desktop installed (`5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App`) and running;
`uiautomation`, `pywinauto`, `comtypes` not installed; Tesseract/OCR not installed; `numpy` present;
`mss` absent (Pillow fallback).

## Five components

1. **Desktop Perception** (`perception.py`) - screenshot, monitor geometry, DPI scale, active window, window list. Reuses `desktop_vision`.
2. **UI Element Discovery** (`elements.py`) - Windows UI Automation via `uiautomation` (declared dependency) with a Win32 fallback; returns semantic elements (name, control type, automation id, class, bounds, enabled, focused). Supports scoped search per window and text matching.
3. **Interaction Engine** (`interaction.py`) - element-targeted click, type, hotkey, focus; wraps `input_control` with emergency-stop checks and a user-input yield check (never fight the user). Coordinates are computed from live element bounds, never hard-coded.
4. **Task Planner** (`planner.py`) - natural language -> structured, validated `ComputerPlan` (Pydantic). Deterministic WhatsApp template plus an optional Ollama JSON path. Step kinds are restricted (`observe`, `open_app`, `focus_window`, `find_element`, `click`, `type_text`, `press_keys`, `wait`, `verify`, `external_send`). The LLM can never emit shell or free-form actions.
5. **Execution Verifier** (`verifier.py`) - after each step: element exists / window focused / text present in a control; at the end: the outgoing message is visible in the conversation. A step never reports success without a check.

## Safety model

- Every mutating step executes through `SecurityManager.execute_action` using existing allowlisted actions (`open_app`, `keyboard_op`, `mouse_op`); no new unrestricted primitive.
- App restriction: the planner may only target an allowlist of applications (WhatsApp first; notepad/calculator/explorer for generic tests).
- `external_send` (Enter in the message box) requires `confirm=true` and a matching preview token from the plan.
- Stop on: ambiguous contact, missing app, unexpected dialog, timeout, focused window mismatch, cancelled plan, emergency stop.
- Screenshots stay local; no continuous capture (capture only on explicit step).

## Waves

### Wave 1 - Perception + schemas
`computer_use` package, Pydantic schemas, perception snapshot (screen, window, DPI), unit tests.
**Exit:** snapshot returns real monitor/window data; tests pass.

### Wave 2 - UI element discovery
Install `uiautomation` (declared), implement UIA backend + Win32 fallback, semantic search, tests against a real app window (Notepad/WhatsApp).
**Exit:** elements of a live window are listed with names/types/bounds.

### Wave 3 - Interaction + verification
Element-targeted click/type/hotkey through the security layer, user-input yield, post-step verification, cancellation. Tests with a scratch app (Notepad) using a temp file.
**Exit:** type + verify text in Notepad end-to-end, then close it.

### Wave 4 - Planner + orchestrator/API integration
`ComputerPlan` validation, WhatsApp template, optional Ollama planner, API routes (`/api/computer/observe|elements|plan|execute|status`), NLU intent, floating-UI approval. Dry-run by default.
**Exit:** "Send Rahul a WhatsApp message saying I'll be 15 minutes late" produces a validated plan with the recipient and message preview, without sending.

### Wave 5 - WhatsApp workflow + final E2E
Open WhatsApp, search contact, disambiguate, verify header, compose, preview, approval, send, verify outgoing bubble.
**Exit:** full flow verified up to the approval gate; the actual send is executed only with explicit user approval in the live UI (never in automated tests).

## Dependencies

- Add `uiautomation` (+ its `comtypes` dependency) for Windows UI Automation. Justified: it is the only way to do semantic element discovery; Win32 child windows are insufficient for modern apps.
- No Rust changes. No OCR dependency (Tesseract absent); screenshots remain the fallback evidence.

## Preservation

Backend/API/CLI/Rust/SQLite/security remain; new code is additive. Existing 127 backend + 49 desktop tests must stay green. Backup before changes: `.backup/<timestamp>-computer-use`.

## Out of scope

Other subsystems, multi-user support, cloud services, always-on screen capture.
