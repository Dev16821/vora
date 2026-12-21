from desktop.bar import MAX_REPLY_CHARS, FloatingBar
from desktop.config import DesktopConfig
from desktop.state import BarState
from desktop.tray import make_icon


def _bar(tmp_path, qapp) -> FloatingBar:
    return FloatingBar(DesktopConfig(tmp_path / "desktop.json"))


def test_bar_constructs(tmp_path, qapp):
    bar = _bar(tmp_path, qapp)
    assert "Ask VORA" in bar.input.placeholderText()
    assert bar.state() == BarState.IDLE
    bar.deleteLater()


def test_reply_display_and_truncation(tmp_path, qapp):
    bar = _bar(tmp_path, qapp)
    bar.set_reply("hello")
    assert bar.reply.text() == "hello"
    assert bar.reply.isHidden() is False
    assert bar.reply.objectName() == "reply"

    bar.set_reply("x" * (MAX_REPLY_CHARS + 50))
    assert len(bar.reply.text()) == MAX_REPLY_CHARS + 1
    assert bar.reply.text().endswith("…")

    bar.set_reply("boom", error=True)
    assert bar.reply.objectName() == "error"

    bar.clear_reply()
    assert bar.reply.isHidden() is True
    bar.deleteLater()


def test_show_toggle_and_close_hides(tmp_path, qapp):
    bar = _bar(tmp_path, qapp)
    bar.show_bar()
    assert bar.isVisible()
    bar.toggle()
    assert not bar.isVisible()
    bar.toggle()
    assert bar.isVisible()
    bar.close()  # close must hide, not destroy
    assert not bar.isVisible()
    bar.deleteLater()


def test_states_drive_input(tmp_path, qapp):
    bar = _bar(tmp_path, qapp)
    bar.set_state(BarState.THINKING)
    assert bar.state() == BarState.THINKING
    assert bar.input.isEnabled() is False
    bar.set_state(BarState.ERROR)
    assert bar.state() == BarState.ERROR
    bar.set_state(BarState.IDLE)
    assert bar.input.isEnabled() is True
    bar.deleteLater()


def test_position_persisted(tmp_path, qapp):
    config = DesktopConfig(tmp_path / "desktop.json")
    bar = FloatingBar(config)
    bar.move(10, 20)
    bar._save_position()
    assert DesktopConfig(tmp_path / "desktop.json").get("bar_x") == 10
    assert DesktopConfig(tmp_path / "desktop.json").get("bar_y") == 20
    bar.deleteLater()


def test_themes_apply(tmp_path, qapp):
    bar = _bar(tmp_path, qapp)
    bar.apply_theme("light")
    assert "background" in bar.styleSheet()
    bar.apply_theme("dark")
    bar.deleteLater()


def test_escape_hides_bar(tmp_path, qapp):
    from PySide6 import QtCore
    from PySide6.QtTest import QTest

    bar = _bar(tmp_path, qapp)
    bar.show_bar()
    assert bar.isVisible()
    QTest.keyClick(bar.input, QtCore.Qt.Key.Key_Escape)
    qapp.processEvents()
    assert not bar.isVisible()
    bar.deleteLater()


def test_quit_button_emits(tmp_path, qapp):
    bar = _bar(tmp_path, qapp)
    seen = []
    bar.quit_requested.connect(lambda: seen.append(True))
    bar.quit_btn.click()
    assert seen == [True]
    bar.deleteLater()


def test_tray_icon(qapp):
    icon = make_icon()
    assert not icon.isNull()
