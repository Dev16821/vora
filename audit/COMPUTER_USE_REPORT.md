# Computer Use Engine Report

**Date:** 2026-12-20 · **Phase:** 03-computer-use-engine
**Scope:** reusable desktop-automation engine with a WhatsApp end-to-end workflow.
**Backups:** `.backup/20261219-222447` (pre-desktop) and `.backup/20261220-134625-rust-migration` (pre-engine web files).

## 1. Architecture

Five components in `backend/engines/computer_use/`:

| Component | Module | Responsibility |
|---|---|---|
| Desktop Perception | `perception.py` | Screen geometry, DPI awareness, active window, window list, on-demand screenshot |
| UI Element Discovery | `elements.py` | Windows UI Automation (semantic name/type/id/bounds), Win32 fallback, duplicate-node collapsing |
| Interaction Engine | `interaction.py` | Window focus, element-targeted click/type/hotkey, bounded waits, cancellation; reuses `input_control` |
| Task Planner | `planner.py` | Natural language -> validated `ComputerPlan` (WhatsApp profile) |
| Execution Verifier | `verifier.py` | Window active, element present, element text, visible text, summarized checks |

Execution: `executor.PlanExecutor` runs a plan step by step, stops before the external send and issues a single-use token; `send(token)` presses Enter and verifies the outgoing bubble.

Integration: `POST /api/computer/observe|elements|plan|execute|send`, `GET /api/computer/status`; allowlisted actions `computer_prepare` (SAFE) and `computer_send` (CONFIRM); NLU intent `computer_use`; the existing orchestrator pauses at the send step for approval.

## 2. Files

**Created:** `backend/engines/computer_use/{__init__,schemas,perception,elements,interaction,verifier,planner,executor}.py`;
`backend/tests/test_computer_use_{perception,elements,interaction,planner_executor,routes,integration}.py`;
`.planning/phases/03-computer-use-engine/03-PLAN.md`, `03-SUMMARY.md`.

**Modified:** `backend/app/main.py` (routes, handlers), `models.py` (request schemas), `security.py` (2 actions), `nlu.py` (intent), `backend/requirements.txt` (uiautomation), `README.md`, `FEATURES.md`, `.planning/ROADMAP.md`, `.planning/STATE.md`.

**Removed:** the Qt scratch-window live test (misleading proxy; the real target is WhatsApp).

## 3. Dependencies

- Added: `uiautomation` 2.0.29 and its dependency `comtypes` 1.5.0 (Windows UI Automation).
- Not added: OCR (Tesseract absent), image matching, Rust extensions.

## 4. Test results

`py -m pytest backend/tests -q` -> **179 passed, 1 skipped**.
Live runs: WhatsApp search-box typing verified; ambiguous contact stopped safely; prepare reached the approval gate; approved send delivered and verified in the chat.

## 5. Verified capabilities

- Real UIA discovery in WhatsApp (WebView2 tree) with duplicate-node handling.
- Element-targeted typing with post-step value verification and cleanup.
- Recipient disambiguation: multiple chats -> stop with a clear error.
- Prepare/approve/send token split; tokens are single use and expire.
- Approved live send to the direct Rahul Gandhi chat with header verification and outgoing-bubble verification (`TextControl at (1598, 839)`).
- Installed applications, running apps, screenshots and window lists reused from existing engines.
- Security: only allowlisted primitives execute; arbitrary shell commands remain blocked.

## 6. Known limitations

- The planner recognizes WhatsApp message shapes only; Instagram and email profiles are not implemented.
- OCR fallback unavailable (no Tesseract binary).
- Speech-to-text unavailable (no mic/model).
- The floating UI approval-card path is covered by unit/integration tests but was not clicked live; the send was executed through the executor with explicit user approval.
- WhatsApp UI changes can break element queries; queries are semantic but app-specific.
- Each UIA lookup walks the tree (a few hundred ms); no caching yet.
- Sending depends on the user's WhatsApp session being signed in.

## 7. Rust decision

Rust was not used for the engine. The hot path is UI Automation COM calls, HTTP and UI waits - I/O and OS-bound, not CPU-bound - and the existing Rust scraping worker is untouched. Python with `uiautomation` keeps one language across orchestration, schemas and Windows APIs. No measurable benefit justified a mixed-language rewrite; the recommendation is **not** to migrate this subsystem to Rust.
