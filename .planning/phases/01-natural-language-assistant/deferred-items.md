# Deferred Items - Phase 01

Out-of-scope discoveries during plan execution. Not fixed here.

## 01-01 execution (2026-12-19)

### Pre-existing test failure: `backend/tests/test_cli.py::test_interactive_open_alias_list_close_and_exit`

- **Symptom:** `assert "1. Notepad" in text` fails.
- **Why:** The test does not patch `app_control.discover_installed_applications`, so `list applications` merges the real installed applications of the machine. On this machine discovery returns entries that sort before "Notepad" (e.g. "ActionsMcpHost"), so Notepad can never be item 1.
- **Relation to plan 01-01:** Unrelated. The failure comes from environment-dependent app discovery in an untouched code path (`_combined_application_list` / `list_applications`); every other CLI and core test passes (`25 passed, 1 deselected` after deselecting it, `82 passed` across the whole suite).
- **Suggested fix (later):** Patch `backend.cli.app_control.discover_installed_applications` in that test, the way `test_cli_natural_language.py` does.
