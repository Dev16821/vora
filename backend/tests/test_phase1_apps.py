"""Phase 1 automated tests: Windows app discovery, UWP/Win32 launch, verification, and activity logging."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.db import Database  # noqa: E402
from backend.app.main import create_app  # noqa: E402
from backend.engines import app_control  # noqa: E402


def test_legacy_application_registry_migrates_metadata_without_losing_custom_rows(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.db"
    connection = sqlite3.connect(db_path)
    connection.execute(
        """
        CREATE TABLE app_registry (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            executable TEXT NOT NULL,
            application_type TEXT NOT NULL DEFAULT 'win32',
            category TEXT NOT NULL DEFAULT 'general',
            aliases_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL
        )
        """
    )
    connection.execute(
        "INSERT INTO app_registry (id, name, executable, created_at) VALUES (?, ?, ?, ?)",
        ("custom-old", "Old Custom App", r"C:\Apps\old.exe", "2024-01-01T00:00:00+00:00"),
    )
    connection.commit()
    connection.close()

    db = Database(db_path)
    migrated = db.find_app("Old Custom App")
    assert migrated is not None
    assert migrated["is_custom"] == 1
    assert migrated["discovery_source"] == "legacy"
    assert migrated["launch_method"] == "executable"
    assert migrated["last_opened_at"] is None
    db.close()


def test_registry_metadata_survives_refresh_and_reopen(tmp_path: Path) -> None:
    db_path = tmp_path / "apps.db"
    custom_exe = tmp_path / "custom.exe"
    discovered_exe = tmp_path / "discovered.exe"
    custom_exe.write_bytes(b"custom")
    discovered_exe.write_bytes(b"discovered")
    db = Database(db_path)

    custom = db.upsert_app(
        name="CustomPad",
        executable=str(custom_exe),
        aliases=["my pad"],
        application_type="win32",
    )
    db.sync_discovered_apps(
        [
            {
                "display_name": "CustomPad",
                "aliases": ["custompad"],
                "application_type": "win32",
                "launch_identifier": str(discovered_exe),
                "discovery_source": "path",
                "launch_method": "executable",
            },
            {
                "display_name": "NewTool",
                "aliases": ["new tool"],
                "application_type": "win32",
                "launch_identifier": str(discovered_exe),
                "discovery_source": "registry_app_paths",
                "launch_method": "executable",
            },
        ]
    )
    db.mark_app_opened(custom["id"], "CustomPad.exe")
    db.close()

    reopened = Database(db_path)
    persisted_custom = reopened.find_app("my pad")
    persisted_discovered = reopened.find_app("new tool")
    assert persisted_custom is not None
    assert persisted_custom["executable"] == str(custom_exe)
    assert persisted_custom["discovery_source"] == "custom"
    assert persisted_custom["is_custom"] == 1
    assert persisted_custom["last_opened_at"]
    assert persisted_custom["last_process_name"] == "CustomPad.exe"
    assert persisted_discovered is not None
    assert persisted_discovered["discovery_source"] == "registry_app_paths"
    assert persisted_discovered["launch_method"] == "executable"
    reopened.close()


def test_register_custom_application_launches_by_alias_and_logs_verification(tmp_path: Path) -> None:
    executable = tmp_path / "custom.exe"
    executable.write_bytes(b"not an executable; launch is mocked")
    app = create_app(db_path=tmp_path / "custom.db")
    client = TestClient(app)

    registered = client.post(
        "/api/applications/register",
        json={
            "name": "CustomPad",
            "executable": str(executable),
            "aliases": ["my pad"],
            "application_type": "win32",
        },
    )
    assert registered.status_code == 200
    assert registered.json()["discovery_source"] == "custom"
    assert registered.json()["aliases"] == ["my pad"]

    with patch(
        "backend.engines.app_control.open_application",
        return_value={
            "ok": True,
            "app_name": "my pad",
            "display_name": "CustomPad",
            "application_type": "win32",
            "launch_identifier": str(executable),
            "target": str(executable),
            "method": "popen",
            "verified": True,
            "verification_detail": "new_process",
            "pid": 8765,
        },
    ) as launch:
        launched = client.post("/api/apps/open", json={"app_name": "my pad"})

    assert launched.status_code == 200
    assert launched.json()["verified"] is True
    assert launch.call_args.kwargs["registered_app"]["executable"] == str(executable)
    persisted = app.state.db.find_app("CustomPad")
    assert persisted is not None and persisted["last_opened_at"]
    activities = client.get("/api/activities").json()["activities"]
    success = next(item for item in activities if item["event_type"] == "APPLICATION_LAUNCH_SUCCESS")
    assert success["metadata"]["requested_application"] == "my pad"
    assert success["metadata"]["resolved_application"] == "CustomPad"
    assert success["metadata"]["verified"] is True


def test_close_api_requires_confirmation_before_force_termination(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "close.db")
    client = TestClient(app)
    with patch("backend.engines.app_control.close_application") as close:
        denied = client.post(
            "/api/apps/close",
            json={"app_name": "Notepad", "force": True, "confirm": False},
        )
    assert denied.status_code == 403
    close.assert_not_called()
    denied_log = client.get("/api/activities").json()["activities"]
    assert any(
        event["event_type"] == "APPLICATION_CLOSE"
        and event["status"] == "denied"
        and event["metadata"]["verified"] is False
        for event in denied_log
    )

    graceful_result = {
        "ok": False,
        "app_name": "Notepad",
        "process_name": "notepad.exe",
        "pid": 3456,
        "operation": "graceful_close",
        "forced": False,
        "verified": False,
        "verification_status": "process_still_running",
        "requires_confirmation": True,
    }
    forced_result = {
        "ok": True,
        "app_name": "Notepad",
        "process_name": "notepad.exe",
        "pid": 3456,
        "operation": "force_terminate",
        "forced": True,
        "verified": True,
        "verification_status": "process_exited",
    }
    with patch(
        "backend.engines.app_control.close_application",
        side_effect=[graceful_result, forced_result],
    ) as close:
        result = client.post(
            "/api/apps/close",
            json={"app_name": "Notepad", "pid": 3456, "force": True, "confirm": True},
        )
    assert result.status_code == 200
    assert result.json()["forced"] is True
    assert close.call_args_list[0].kwargs.get("force", False) is False
    assert close.call_args_list[1].kwargs["force"] is True
    assert close.call_args_list[1].kwargs["pid"] == 3456


def test_unverified_launch_is_failed_by_chat_orchestrator(tmp_path: Path) -> None:
    executable = tmp_path / "notepad.exe"
    executable.write_bytes(b"launch is mocked")
    app = create_app(db_path=tmp_path / "unverified-chat.db")
    app.state.db.upsert_app(
        name="Notepad",
        executable=str(executable),
        aliases=["notepad"],
        application_type="win32",
    )
    client = TestClient(app)
    with patch(
        "backend.engines.app_control.open_application",
        return_value={
            "ok": False,
            "app_name": "Notepad",
            "display_name": "Notepad",
            "verified": False,
            "verification_detail": "unconfirmed_after_timeout",
            "error": "Launch was not verified.",
        },
    ):
        response = client.post(
            "/api/chat",
            json={"message": "open Notepad", "execute": True, "use_ai_fallback": False},
        )
    assert response.status_code == 200
    assert response.json()["task"]["status"] == "failed"
    assert "not verified" in response.json()["task"]["error"].lower()


def test_discover_installed_applications_real_windows() -> None:
    """Real Windows discovery should find installed apps (e.g. Notepad/Camera/Edge) offline."""
    apps = app_control.discover_installed_applications(include_uwp=True, refresh=True)
    assert isinstance(apps, list)
    assert len(apps) > 0
    names_lower = {a["display_name"].lower() for a in apps}
    assert "notepad" in names_lower or "calculator" in names_lower or "camera" in names_lower
    for entry in apps[:10]:
        assert "display_name" in entry
        assert "application_type" in entry
        assert "launch_identifier" in entry
        assert "aliases" in entry


def test_uwp_discovery_ignores_start_items_without_launchable_app_ids() -> None:
    payload = (
        '[{"Name":"Camera","AppID":"Microsoft.WindowsCamera_8wekyb3d8bbwe!App"},'
        '{"Name":"Shell Ghost","AppID":"CNEventWindowClass"},'
        '{"Name":"Legacy App","AppID":"C:\\\\Apps\\\\Legacy.exe"}]'
    )
    with patch.dict(app_control._UWP_CACHE, {"timestamp": 0.0, "apps": []}):
        with patch(
            "backend.engines.app_control.subprocess.run",
            return_value=MagicMock(returncode=0, stdout=payload),
        ):
            apps = app_control._discover_uwp_start_apps(refresh=True)
    assert [app["display_name"] for app in apps] == ["Camera", "Legacy App"]
    assert apps[0]["application_type"] == "uwp"
    assert apps[1]["application_type"] == "win32"


def test_open_uwp_camera_and_verify_new_process() -> None:
    """UWP apps like Camera should resolve via Get-StartApps, launch via AppsFolder, and verify."""
    fake_uwp = [
        {
            "display_name": "Camera",
            "aliases": ["camera"],
            "application_type": "uwp",
            "launch_identifier": "Microsoft.WindowsCamera_8wekyb3d8bbwe!App",
        }
    ]
    fake_proc = MagicMock()
    fake_proc.pid = 9001
    fake_proc.poll.return_value = None

    baseline_proc = MagicMock()
    baseline_proc.info = {"pid": 100, "name": "System"}
    launched_proc = MagicMock()
    launched_proc.info = {"pid": 9002, "name": "WindowsCamera.exe"}

    with (
        patch("backend.engines.app_control.shutil.which", return_value=None),
        patch("backend.engines.app_control._discover_registry_app_paths", return_value=[]),
        patch("backend.engines.app_control._find_start_menu_shortcut", return_value=None),
        patch("backend.engines.app_control._discover_uwp_start_apps", return_value=fake_uwp),
        patch("backend.engines.app_control._get_window_titles_by_pid", return_value={}),
        patch(
            "backend.engines.app_control.psutil.process_iter",
            side_effect=[
                [baseline_proc],
                [baseline_proc, launched_proc],
            ],
        ),
        patch("backend.engines.app_control.subprocess.Popen", return_value=fake_proc) as mock_popen,
    ):
        res = app_control.open_application("Camera", verify_timeout=0.5)
        assert res["ok"] is True
        assert res["application_type"] == "uwp"
        assert res["launch_identifier"] == "Microsoft.WindowsCamera_8wekyb3d8bbwe!App"
        assert res["verified"] is True
        assert res["verification_detail"] == "new_process"
        assert res["pid"] == 9002
        mock_popen.assert_called_once_with(
            ["explorer.exe", r"shell:AppsFolder\Microsoft.WindowsCamera_8wekyb3d8bbwe!App"],
            shell=False,
        )


def test_open_unavailable_application_raises_file_not_found() -> None:
    with (
        patch("backend.engines.app_control.shutil.which", return_value=None),
        patch("backend.engines.app_control._discover_registry_app_paths", return_value=[]),
        patch("backend.engines.app_control._find_start_menu_shortcut", return_value=None),
        patch("backend.engines.app_control._discover_uwp_start_apps", return_value=[]),
    ):
        with pytest.raises(FileNotFoundError, match="not installed"):
            app_control.open_application("NonExistentAppXYZ123")


def test_open_application_detects_immediate_crash() -> None:
    crashed_proc = MagicMock()
    crashed_proc.pid = 7777
    crashed_proc.poll.return_value = 1
    crashed_proc.returncode = 1

    with (
        patch("backend.engines.app_control.shutil.which", return_value=r"C:\Apps\broken.exe"),
        patch("backend.engines.app_control.psutil.process_iter", return_value=[]),
        patch("backend.engines.app_control._get_window_titles_by_pid", return_value={}),
        patch("backend.engines.app_control.subprocess.Popen", return_value=crashed_proc),
    ):
        with pytest.raises(RuntimeError, match="exited immediately"):
            app_control.open_application("broken", args=["--bad"], verify_timeout=0.5)


def test_phase1_api_endpoints_and_activity_log(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "phase1.db")
    client = TestClient(app)

    fake_apps = [
        {
            "display_name": "Notepad",
            "aliases": ["notepad"],
            "application_type": "win32",
            "launch_identifier": r"C:\Windows\System32\notepad.exe",
        },
        {
            "display_name": "Camera",
            "aliases": ["camera"],
            "application_type": "uwp",
            "launch_identifier": "Microsoft.WindowsCamera_8wekyb3d8bbwe!App",
        },
    ]

    with patch("backend.engines.app_control.discover_installed_applications", return_value=fake_apps):
        r = client.get("/api/applications")
        assert r.status_code == 200
        data = r.json()
        assert data["total"] == 2
        assert any(a["display_name"] == "Camera" for a in data["applications"])

    # Successful launch via /api/applications/launch
    with patch(
        "backend.engines.app_control.open_application",
        return_value={
            "ok": True,
            "app_name": "Camera",
            "display_name": "Camera",
            "application_type": "uwp",
            "launch_identifier": "Microsoft.WindowsCamera_8wekyb3d8bbwe!App",
            "target": "Microsoft.WindowsCamera_8wekyb3d8bbwe!App",
            "method": "uwp_appsfolder",
            "verified": True,
            "verification_detail": "new_process",
            "pid": 1234,
        },
    ):
        r_ok = client.post("/api/applications/launch", json={"app_name": "Camera"})
        assert r_ok.status_code == 200
        assert r_ok.json()["verified"] is True

    # Unavailable app via /api/chat
    with (
        patch("backend.engines.app_control.shutil.which", return_value=None),
        patch("backend.engines.app_control._discover_registry_app_paths", return_value=[]),
        patch("backend.engines.app_control._find_start_menu_shortcut", return_value=None),
        patch("backend.engines.app_control._discover_uwp_start_apps", return_value=[]),
    ):
        r_fail = client.post("/api/chat", json={"message": "open NonExistentAppXYZ123", "execute": True})
        assert r_fail.status_code == 200
        chat_data = r_fail.json()
        assert chat_data["task"]["status"] == "failed"
        assert "Failed:" in chat_data["reply"]

    # Verify real activity events were recorded in SQLite
    r_act = client.get("/api/activities")
    assert r_act.status_code == 200
    events = r_act.json()["activities"]
    event_types = [e["event_type"] for e in events]
    assert "APPLICATION_SEARCH_STARTED" in event_types
    assert "APPLICATION_FOUND" in event_types
    assert "APPLICATION_LAUNCH_SUCCESS" in event_types
    assert "COMMAND_RECEIVED" in event_types
    assert "APPLICATION_NOT_FOUND" in event_types


def test_open_uwp_does_not_false_verify_explorer_stub() -> None:
    """UWP verification must ignore the explorer.exe launcher stub PID."""
    fake_uwp = [
        {
            "display_name": "Camera",
            "aliases": ["camera"],
            "application_type": "uwp",
            "launch_identifier": "Microsoft.WindowsCamera_8wekyb3d8bbwe!App",
        }
    ]
    explorer_proc = MagicMock()
    explorer_proc.pid = 9001
    explorer_proc.poll.return_value = None

    baseline_proc = MagicMock()
    baseline_proc.info = {"pid": 100, "name": "System"}
    stub_proc = MagicMock()
    stub_proc.info = {"pid": 9001, "name": "explorer.exe"}

    with (
        patch("backend.engines.app_control.shutil.which", return_value=None),
        patch("backend.engines.app_control._discover_registry_app_paths", return_value=[]),
        patch("backend.engines.app_control._find_start_menu_shortcut", return_value=None),
        patch("backend.engines.app_control._discover_uwp_start_apps", return_value=fake_uwp),
        patch("backend.engines.app_control._get_window_titles_by_pid", return_value={}),
        patch(
            "backend.engines.app_control.psutil.process_iter",
            side_effect=[
                [baseline_proc],
                [baseline_proc, stub_proc],
                [baseline_proc, stub_proc],
                [baseline_proc, stub_proc],
                [baseline_proc, stub_proc],
            ],
        ),
        patch("backend.engines.app_control.subprocess.Popen", return_value=explorer_proc),
    ):
        res = app_control.open_application("Camera", verify_timeout=0.05)
        assert res["verified"] is False
        assert res["verification_detail"] == "unconfirmed_after_timeout"


def test_start_menu_shortcut_prefers_exact_match_over_substring() -> None:
    shortcuts = [
        {"display_name": "WordPad", "launch_identifier": r"C:\StartMenu\WordPad.lnk"},
        {"display_name": "Word", "launch_identifier": r"C:\StartMenu\Word.lnk"},
    ]
    with patch("backend.engines.app_control._find_start_menu_shortcuts", return_value=shortcuts):
        hit = app_control._find_start_menu_shortcut("word")
        assert hit is not None
        assert hit.name == "Word.lnk"


def test_unverified_launch_records_unconfirmed_activity_and_custom_alias(tmp_path: Path) -> None:
    app = create_app(db_path=tmp_path / "unconfirmed.db")
    client = TestClient(app)

    with patch(
        "backend.engines.app_control.open_application",
        return_value={
            "ok": True,
            "app_name": "Camera",
            "display_name": "Camera",
            "application_type": "uwp",
            "launch_identifier": "Microsoft.WindowsCamera_8wekyb3d8bbwe!App",
            "target": "Microsoft.WindowsCamera_8wekyb3d8bbwe!App",
            "method": "uwp_appsfolder",
            "verified": False,
            "verification_detail": "unconfirmed_after_timeout",
            "pid": None,
        },
    ):
        r = client.post("/api/applications/launch", json={"app_name": "Camera"})
        assert r.status_code == 200
        assert r.json()["verified"] is False

    events = client.get("/api/activities").json()["activities"]
    event_types = [e["event_type"] for e in events]
    assert "APPLICATION_LAUNCH_UNCONFIRMED" in event_types
    assert "APPLICATION_LAUNCH_SUCCESS" not in event_types

    # Configurable SQLite alias in app_registry
    app.state.db.upsert_app(
        name="CustomPad",
        executable=r"C:\Windows\System32\notepad.exe",
        aliases=["mycustompad"],
        application_type="win32",
    )
    resolved = app_control.resolve_application(
        "mycustompad",
        extra_aliases={"mycustompad": [r"C:\Windows\System32\notepad.exe"]},
    )
    assert resolved["launch_identifier"].lower().endswith("notepad.exe")
