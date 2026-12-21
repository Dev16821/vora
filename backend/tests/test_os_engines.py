"""Unit tests for VORA offline-first Windows OS engines."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

# Ensure backend/ is importable
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from engines import app_control, desktop_vision, file_manager, input_control


# ---------------------------------------------------------------------------
# file_manager.py tests
# ---------------------------------------------------------------------------


def test_file_manager_crud_and_search(tmp_path: Path) -> None:
    sub = tmp_path / "docs"
    res = file_manager.create_directory(str(sub))
    assert res["ok"] is True
    assert sub.is_dir()

    f1 = sub / "report_q1.txt"
    f1.write_text("hello vora", encoding="utf-8")
    f2 = sub / "notes.md"
    f2.write_text("# Notes", encoding="utf-8")

    meta = file_manager.get_metadata(str(f1))
    assert meta["name"] == "report_q1.txt"
    assert meta["extension"] == ".txt"
    assert meta["size_bytes"] == 10
    assert meta["is_file"] is True

    found = file_manager.search_files(directory=str(tmp_path), query="report", extension="txt")
    assert len(found) == 1
    assert found[0]["name"] == "report_q1.txt"

    renamed = file_manager.rename_file(str(f1), "report_final.txt")
    assert Path(renamed["new_path"]).exists()
    assert not f1.exists()

    copied = file_manager.copy_file(renamed["new_path"], str(tmp_path / "report_copy.txt"))
    assert Path(copied["dst_path"]).exists()

    moved_dir = tmp_path / "archive"
    moved_dir.mkdir()
    moved = file_manager.move_file(copied["dst_path"], str(moved_dir))
    assert Path(moved["new_path"]).parent == moved_dir

    deleted = file_manager.delete_file(moved["new_path"], use_trash=False)
    assert deleted["ok"] is True
    assert not Path(moved["new_path"]).exists()


def test_file_manager_rename_rejects_traversal(tmp_path: Path) -> None:
    f = tmp_path / "sample.txt"
    f.write_text("x", encoding="utf-8")
    with pytest.raises(ValueError):
        file_manager.rename_file(str(f), "../evil.txt")


def test_file_manager_open_file_uses_startfile(tmp_path: Path) -> None:
    f = tmp_path / "demo.txt"
    f.write_text("demo", encoding="utf-8")
    with patch("engines.file_manager.os.startfile", create=True) as mock_start:
        res = file_manager.open_file(str(f))
        assert res["ok"] is True
        mock_start.assert_called_once_with(str(f.resolve()))


def test_file_manager_organize_plan_requires_approval(tmp_path: Path) -> None:
    (tmp_path / "a.pdf").write_text("pdf", encoding="utf-8")
    (tmp_path / "b.png").write_text("png", encoding="utf-8")
    (tmp_path / "c.py").write_text("print(1)", encoding="utf-8")

    plan = file_manager.build_organize_plan(str(tmp_path))
    assert plan["requires_approval"] is True
    assert plan["approved"] is False
    assert plan["count"] == 3
    assert plan["groups"] == {"Documents": 1, "Images": 1, "Code": 1}
    # Plan building must not modify files on disk
    assert (tmp_path / "a.pdf").exists()

    with pytest.raises(PermissionError):
        file_manager.execute_organize_plan(plan)

    executed = file_manager.execute_organize_plan(plan, approved=True)
    assert executed["ok"] is True
    assert executed["moved_count"] == 3
    assert (tmp_path / "Documents" / "a.pdf").exists()
    assert (tmp_path / "Images" / "b.png").exists()
    assert (tmp_path / "Code" / "c.py").exists()


# ---------------------------------------------------------------------------
# app_control.py tests
# ---------------------------------------------------------------------------


def test_app_control_list_running_apps() -> None:
    apps = app_control.list_running_apps(include_background=True)
    assert isinstance(apps, list)
    assert len(apps) > 0
    assert all("pid" in a and "name" in a for a in apps)


def test_app_control_open_rejects_injection() -> None:
    with pytest.raises(ValueError):
        app_control.open_application("notepad & calc")
    with pytest.raises(ValueError):
        app_control.open_application(r"C:\Windows\notepad.exe")


def test_app_control_open_safe_alias() -> None:
    with (
        patch("engines.app_control.shutil.which", return_value=r"C:\Windows\System32\notepad.exe"),
        patch("engines.app_control.os.startfile", create=True) as mock_start,
        patch("engines.app_control._snapshot_processes_and_windows", return_value=(set(), {})),
        patch(
            "engines.app_control._verify_launch",
            return_value={
                "verified": True,
                "verification_detail": "new_process",
                "pid": 4321,
                "window_title": "Untitled - Notepad",
            },
        ),
    ):
        res = app_control.open_application("notepad")
        assert res["ok"] is True
        assert res["verified"] is True
        mock_start.assert_called_once_with(r"C:\Windows\System32\notepad.exe")


def test_app_control_close_blocks_protected_process() -> None:
    with pytest.raises(ValueError, match="protected system process"):
        app_control.close_application("lsass.exe")


def test_app_control_close_requests_confirmation_before_force() -> None:
    mock_proc = MagicMock()
    mock_proc.info = {"pid": 4321, "name": "notepad.exe", "exe": None}

    with (
        patch("engines.app_control.psutil.process_iter", return_value=[mock_proc]),
        patch("engines.app_control._get_window_titles_by_pid", return_value={}),
        patch("engines.app_control._request_window_close", return_value=False),
        patch("engines.app_control._wait_for_process_exit", return_value=False),
        patch(
            "engines.app_control.subprocess.run",
            return_value=MagicMock(returncode=1, stdout="", stderr="No graceful exit"),
        ) as run_spy,
    ):
        res = app_control.close_application("notepad")
        assert res["ok"] is False
        assert res["requires_confirmation"] is True
        assert res["verified"] is False
        assert res["process_name"] == "notepad.exe"
        run_spy.assert_called_once_with(
            ["taskkill", "/PID", "4321"],
            shell=False,
            capture_output=True,
            text=True,
            timeout=10,
        )


def test_app_control_force_close_is_pid_scoped_and_verified() -> None:
    mock_proc = MagicMock()
    mock_proc.info = {"pid": 4321, "name": "notepad.exe", "exe": None}

    with pytest.raises(PermissionError, match="explicit confirmation"):
        app_control.close_application("notepad", force=True)

    with (
        patch("engines.app_control.psutil.process_iter", return_value=[mock_proc]),
        patch("engines.app_control._request_window_close", return_value=False),
        patch("engines.app_control._wait_for_process_exit", side_effect=[False, True]),
        patch(
            "engines.app_control.subprocess.run",
            side_effect=[
                MagicMock(returncode=1, stdout="", stderr="No graceful exit"),
                MagicMock(returncode=0, stdout="SUCCESS", stderr=""),
            ],
        ) as run_spy,
    ):
        res = app_control.close_application("notepad", force=True, confirmed=True)
        assert res["ok"] is True
        assert res["verified"] is True
        assert res["forced"] is True
        assert res["closed_pids"] == [4321]
        assert run_spy.call_args_list[0].args[0] == ["taskkill", "/PID", "4321"]
        assert run_spy.call_args_list[1].args[0] == [
            "taskkill",
            "/PID",
            "4321",
            "/F",
        ]
        assert run_spy.call_count == 2
        run_spy.assert_called_with(
            ["taskkill", "/PID", "4321", "/F"],
            shell=False,
            capture_output=True,
            text=True,
            timeout=10,
        )


def test_app_control_close_non_running_app_raises() -> None:
    with patch("engines.app_control.psutil.process_iter", return_value=[]):
        with pytest.raises(FileNotFoundError, match="No running application"):
            app_control.close_application("notepad")


# ---------------------------------------------------------------------------
# desktop_vision.py tests
# ---------------------------------------------------------------------------


def test_desktop_vision_screenshot_and_graceful_ocr(tmp_path: Path) -> None:
    out_file = tmp_path / "shot.png"
    with patch("engines.desktop_vision._find_tesseract_cmd", return_value=None):
        res = desktop_vision.capture_screenshot(save_path=str(out_file), ocr=True, region=(0, 0, 64, 64))
    assert res["ok"] is True
    assert out_file.exists()
    assert res["width"] == 64
    assert res["height"] == 64
    assert res["ocr_available"] is False
    assert res["ocr_text"] == ""


def test_desktop_vision_windows_and_ui_inspection() -> None:
    windows = desktop_vision.list_windows()
    assert isinstance(windows, list)
    active = desktop_vision.active_window()
    assert isinstance(active, dict)
    assert "hwnd" in active
    elements = desktop_vision.inspect_ui_elements(max_elements=10)
    assert isinstance(elements, list)
    assert len(elements) <= 10


# ---------------------------------------------------------------------------
# input_control.py tests
# ---------------------------------------------------------------------------


def test_input_control_emergency_stop_blocks_actions() -> None:
    input_control.set_emergency_stop_checker(lambda: True)
    try:
        with pytest.raises(RuntimeError, match="Emergency stop"):
            input_control.move_mouse(10, 10)
        with pytest.raises(RuntimeError, match="Emergency stop"):
            input_control.click(10, 10)
        with pytest.raises(RuntimeError, match="Emergency stop"):
            input_control.type_text("hello")
        with pytest.raises(RuntimeError, match="Emergency stop"):
            input_control.press_shortcut(["ctrl", "c"])
    finally:
        input_control.set_emergency_stop_checker(None)


def test_input_control_bounds_and_mocked_actions() -> None:
    mock_u32 = MagicMock()
    mock_u32.GetSystemMetrics.side_effect = lambda idx: {76: 0, 77: 0, 78: 1920, 79: 1080}.get(idx, 0)

    with patch("engines.input_control._user32", return_value=mock_u32):
        with pytest.raises(ValueError, match="outside screen bounds"):
            input_control.move_mouse(5000, 100)
        with pytest.raises(ValueError, match="outside screen bounds"):
            input_control.click(-10, 10)

        mv = input_control.move_mouse(100, 200)
        assert mv["ok"] is True
        mock_u32.SetCursorPos.assert_called_with(100, 200)

        dc = input_control.double_click(150, 250)
        assert dc["clicks"] == 2

        rc = input_control.right_click(150, 250)
        assert rc["button"] == "right"

        sc = input_control.scroll(3, 100, 100)
        assert sc["clicks"] == 3

        dr = input_control.drag(10, 10, 50, 50)
        assert dr["ok"] is True

        tt = input_control.type_text("Hi")
        assert tt["length"] == 2
        assert mock_u32.SendInput.call_count == 2

        sa = input_control.select_all()
        assert sa["keys"] == ["ctrl", "a"]
        cp = input_control.copy()
        assert cp["keys"] == ["ctrl", "c"]
        ps = input_control.paste()
        assert ps["keys"] == ["ctrl", "v"]
