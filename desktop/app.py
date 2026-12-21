"""Application wiring: window, tray, hotkey, backend client, lifecycle."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

from PySide6 import QtCore, QtGui, QtWidgets

from .api_client import ApiClient
from .bar import FloatingBar
from .config import DesktopConfig
from .overlay import Annotation, OverlayWindow
from .panel import MessageBubble
from .settings_window import SettingsWindow
from .state import BarState
from .tray import VoraTray
from .workers import CallWorker, ChatStreamWorker

DASHBOARD_URL = "http://127.0.0.1:8000/"


def lock_path() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "VORA" / "desktop.lock"


class VoraDesktop(QtCore.QObject):
    """Owns the desktop shell widgets and their backend calls."""

    def __init__(self, app: QtWidgets.QApplication, config: DesktopConfig) -> None:
        super().__init__()
        self.app = app
        self.config = config
        self.client = ApiClient(str(config.get("api_base")))
        self.bar = FloatingBar(config, on_hotkey=self._on_hotkey)
        self.tray = VoraTray()
        self.overlay = OverlayWindow(theme=str(config.get("theme", "dark")))
        self._workers: set[CallWorker] = set()
        self._stream: ChatStreamWorker | None = None
        self._pending: MessageBubble | None = None
        self._conversation_id: str | None = None
        self.settings_window: SettingsWindow | None = None
        self._wire()

    # -- wiring ------------------------------------------------------
    def _wire(self) -> None:
        self.bar.submitted.connect(self._send_chat)
        self.bar.quit_requested.connect(self._exit)
        self.tray.open_requested.connect(self.bar.show_bar)
        self.tray.hide_requested.connect(self.bar.hide_bar)
        self.tray.settings_requested.connect(self._open_settings)
        self.tray.dashboard_requested.connect(self._open_dashboard)
        self.tray.overlay_requested.connect(self._overlay_preview)
        self.tray.emergency_requested.connect(self._emergency_stop)
        self.tray.exit_requested.connect(self._exit)

        panel = self.bar.panel
        panel.history_requested.connect(self._load_history)
        panel.new_conversation_requested.connect(self._new_conversation)
        panel.conversation_selected.connect(self._load_conversation)
        panel.emergency_requested.connect(self._emergency_stop)
        panel.mic_requested.connect(self._voice_input)
        panel.task_panel.approve_requested.connect(self._approve)
        panel.task_panel.cancel_requested.connect(self._cancel_task)
        panel.task_panel.pause_requested.connect(lambda: self._control("pause"))
        panel.task_panel.resume_requested.connect(lambda: self._control("start"))

    def start(self) -> None:
        self.bar.show_bar()
        if bool(self.config.get("overlay_enabled", False)):
            self.overlay.enable(True)
        ok = self.bar.register_hotkey()
        print(f"[vora-desktop] hotkey Ctrl+Space registered: {ok}", flush=True)
        if not ok:
            self.tray.notify(
                "Ctrl+Space is unavailable",
                "Another program is already using it. Use the tray icon instead.",
            )

    def _on_hotkey(self) -> None:
        self.bar.toggle()

    def _track(self, worker: CallWorker) -> None:
        self._workers.add(worker)
        worker.finished.connect(lambda: self._workers.discard(worker))
        worker.start()

    # -- chat --------------------------------------------------------
    def _send_chat(self, text: str) -> None:
        if self._stream is not None:
            return
        self.bar.set_state(BarState.THINKING)
        self.bar.panel.set_phase("Understanding your request…")
        self.bar.panel.add_message("user", text)
        self._pending = self.bar.panel.add_message("assistant", "")
        self._pending.set_meta("thinking…")

        worker = ChatStreamWorker(self.client, text, conversation_id=self._conversation_id)
        worker.frame.connect(self._on_frame)
        worker.failed.connect(self._on_stream_failed)
        worker.completed.connect(self._on_stream_completed)
        worker.finished.connect(self._clear_stream)
        self._stream = worker
        self._workers.add(worker)
        worker.start()

    def _clear_stream(self) -> None:
        worker = self._stream
        self._stream = None
        if worker is not None:
            self._workers.discard(worker)
            worker.deleteLater()

    def _on_frame(self, frame: dict[str, Any]) -> None:
        event = frame.get("event")
        data = frame.get("data") or {}
        if not isinstance(data, dict):
            data = {}

        if event == "intent":
            confidence = round(float(data.get("confidence") or 0) * 100)
            self.bar.panel.set_phase(f"Intent: {data.get('intent')} · {confidence}%")
        elif event == "status":
            stage = data.get("stage")
            if stage == "executing":
                self.bar.set_state(BarState.EXECUTING)
                self.bar.panel.set_phase(f"Executing {data.get('steps')} step(s)…")
            elif stage == "generating":
                self.bar.panel.set_phase(f"Thinking with {data.get('model')}…")
            else:
                self.bar.panel.set_phase(str(stage or "Working…"))
        elif event == "token":
            if self._pending is not None:
                self._pending.set_meta("")
                self._pending.append(str(data.get("text") or ""))
                self.bar.panel.scroll_to_bottom()
        elif event == "task":
            task = data
            self.bar.panel.task_panel.update_task(task)
            status = task.get("status")
            if status in ("queued", "running", "awaiting_approval"):
                self.bar.set_state(BarState.EXECUTING)
            if status == "awaiting_approval" and task.get("pending_approval"):
                self.bar.panel.set_phase("Waiting for your approval…")
                self.overlay.notify(
                    "VORA needs approval",
                    str(task["pending_approval"].get("description") or task.get("title") or ""),
                )
        elif event == "done":
            self._conversation_id = data.get("conversation_id") or self._conversation_id
            if self._pending is not None:
                self._pending.set_text(str(data.get("reply") or self._pending.text()))
                meta = " · ".join(
                    str(value)
                    for value in (
                        data.get("source"),
                        data.get("intent"),
                        f"{round(float(data.get('confidence') or 0) * 100)}%",
                    )
                    if value
                )
                self._pending.set_meta(meta)
                self._pending = None
            if data.get("task"):
                self.bar.panel.task_panel.update_task(data["task"])
            self.bar.panel.set_phase("")
            self.bar.set_state(BarState.IDLE)

    def _on_stream_failed(self, error: str) -> None:
        if self._pending is not None:
            self._pending.set_error()
            self._pending.set_text(f"Request failed: {error}")
            self._pending = None
        self.bar.set_state(BarState.ERROR)
        self.bar.panel.set_phase("")
        self.overlay.notify("VORA error", error)

    def _on_stream_completed(self) -> None:
        if self.bar.state() != BarState.ERROR:
            self.bar.set_state(BarState.IDLE)

    # -- task controls -----------------------------------------------
    def _approve(self, task_id: str, approved: bool) -> None:
        worker = CallWorker(self.client.approve, task_id, approved)
        worker.succeeded.connect(self._task_updated)
        worker.failed.connect(self._task_action_failed)
        self._track(worker)

    def _cancel_task(self, task_id: str) -> None:
        worker = CallWorker(self.client.cancel, task_id)
        worker.succeeded.connect(self._task_updated)
        worker.failed.connect(self._task_action_failed)
        self._track(worker)

    def _control(self, action: str) -> None:
        worker = CallWorker(self.client.control, action)
        worker.succeeded.connect(lambda res: self.bar.panel.set_phase(f"Control: {res.get('mode')}"))
        worker.failed.connect(self._task_action_failed)
        self._track(worker)

    def _task_updated(self, task: Any) -> None:
        if isinstance(task, dict):
            self.bar.panel.task_panel.update_task(task)
            self.bar.panel.add_message("system", f"Task {task.get('status')}: {task.get('title')}")
        self.bar.set_state(BarState.IDLE)

    def _task_action_failed(self, error: str) -> None:
        self.bar.panel.add_message("system", f"Action failed: {error}")
        self.bar.set_state(BarState.ERROR)

    # -- history -----------------------------------------------------
    def _load_history(self) -> None:
        worker = CallWorker(self.client.conversations, 20)
        worker.succeeded.connect(self._history_loaded)
        worker.failed.connect(self._task_action_failed)
        self._track(worker)

    def _history_loaded(self, result: Any) -> None:
        items = result.get("conversations", []) if isinstance(result, dict) else []
        self.bar.panel.show_history(items)

    def _load_conversation(self, conversation_id: str) -> None:
        worker = CallWorker(self.client.messages, conversation_id)
        worker.succeeded.connect(
            lambda result: self._conversation_loaded(conversation_id, result)
        )
        worker.failed.connect(self._task_action_failed)
        self._track(worker)

    def _conversation_loaded(self, conversation_id: str, result: Any) -> None:
        if not isinstance(result, dict):
            return
        self._conversation_id = conversation_id
        self.bar.panel.load_conversation(
            result.get("conversation") or {}, result.get("messages") or []
        )

    def _new_conversation(self) -> None:
        self._conversation_id = None
        self.bar.panel.clear()
        self.bar.input.setFocus()

    # -- voice -------------------------------------------------------
    def _voice_input(self) -> None:
        self.bar.set_state(BarState.LISTENING)
        self.bar.panel.set_phase("Listening for 5 seconds…")
        worker = CallWorker(
            self.client.request,
            "POST",
            "/voice/transcribe",
            json={"duration_seconds": 5},
            timeout=120,
        )
        worker.succeeded.connect(self._voice_done)
        worker.failed.connect(self._voice_failed)
        self._track(worker)

    def _voice_done(self, result: Any) -> None:
        self.bar.set_state(BarState.IDLE)
        text = ""
        error = ""
        if isinstance(result, dict):
            text = str(result.get("text") or "").strip()
            error = str(result.get("error") or "")
        if text:
            self.bar.input.setText(text)
            self.bar.input.setFocus()
            self.bar.panel.set_phase("")
        else:
            self.bar.panel.set_phase(f"Voice unavailable: {error or 'no speech detected'}")

    def _voice_failed(self, error: str) -> None:
        self.bar.set_state(BarState.ERROR)
        self.bar.panel.set_phase(f"Voice failed: {error}")

    # -- tray actions ------------------------------------------------
    def _emergency_stop(self) -> None:
        worker = CallWorker(self.client.emergency_stop, False)
        worker.succeeded.connect(self._emergency_done)
        worker.failed.connect(lambda err: self.tray.notify("Emergency stop failed", err))
        self._track(worker)

    def _emergency_done(self, result: Any) -> None:
        message = result.get("message") if isinstance(result, dict) else "Active"
        self.tray.notify("Emergency stop", str(message))
        self.bar.panel.add_message("system", f"Emergency stop: {message}")
        self.overlay.notify("Emergency stop", str(message))

    def _open_dashboard(self) -> None:
        QtGui.QDesktopServices.openUrl(QtCore.QUrl(DASHBOARD_URL))

    def _open_settings(self) -> None:
        if self.settings_window is None:
            self.settings_window = SettingsWindow(self.client, self.config)
            self.settings_window.theme_changed.connect(self._theme_changed)
            self.settings_window.settings_updated.connect(self._settings_updated)
            self.settings_window.overlay_toggled.connect(self._overlay_toggled)
        self.settings_window.show()
        self.settings_window.raise_()
        self.settings_window.activateWindow()

    def _theme_changed(self, theme: str) -> None:
        self.config.update(theme=theme)
        self.bar.apply_theme(theme)
        self.overlay.set_theme(theme)

    def _settings_updated(self, settings: dict[str, Any]) -> None:
        theme = settings.get("theme")
        if theme in ("dark", "light"):
            self._theme_changed(theme)

    def _overlay_toggled(self, enabled: bool) -> None:
        self.overlay.enable(enabled)

    def _overlay_preview(self) -> None:
        self.overlay.enable(True)
        worker = CallWorker(
            self.client.request,
            "POST",
            "/vision/screenshot",
            json={"ocr": False},
            timeout=30,
        )
        worker.succeeded.connect(self._overlay_screenshot)
        worker.failed.connect(lambda err: self.overlay.notify("Overlay preview failed", err))
        self._track(worker)

        windows = CallWorker(self.client.request, "GET", "/vision/windows", timeout=15)
        windows.succeeded.connect(self._overlay_windows)
        self._track(windows)

    def _overlay_screenshot(self, result: Any) -> None:
        if not isinstance(result, dict):
            return
        image = result.get("image_base64")
        if isinstance(image, str):
            self.overlay.show_screenshot(image)
            self.overlay.notify("Screen preview", "Captured the current desktop.")

    def _overlay_windows(self, result: Any) -> None:
        if not isinstance(result, dict):
            return
        annotations = []
        for window in (result.get("windows") or [])[:10]:
            rect = window.get("rect") or {}
            if not rect.get("width") or not rect.get("height"):
                continue
            annotations.append(
                Annotation(
                    x=int(rect.get("left", 0)),
                    y=int(rect.get("top", 0)),
                    width=int(rect.get("width", 0)),
                    height=int(rect.get("height", 0)),
                    text=str(window.get("title") or window.get("process_name") or ""),
                )
            )
        self.overlay.highlight(annotations)

    def _exit(self) -> None:
        self.bar.unregister_hotkey()
        self.overlay.enable(False)
        self.app.quit()


def main(argv: list[str] | None = None) -> int:
    raw_args = list(argv if argv is not None else sys.argv)
    smoke_seconds = 0
    smoke_prompt: str | None = None
    if "--smoke" in raw_args:
        raw_args = [arg for arg in raw_args if arg != "--smoke"]
        smoke_seconds = int(os.environ.get("VORA_SMOKE_SECONDS", "8") or 8)
    for arg in list(raw_args):
        if arg.startswith("--smoke-prompt="):
            smoke_prompt = arg.split("=", 1)[1]
            raw_args.remove(arg)

    app = QtWidgets.QApplication(raw_args)
    app.setApplicationName("VORA")
    app.setApplicationDisplayName("VORA")
    app.setQuitOnLastWindowClosed(False)

    path = lock_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = QtCore.QLockFile(str(path))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        print("VORA desktop is already running.")
        return 1
    app._vora_lock = lock  # type: ignore[attr-defined]  # keep it alive

    config = DesktopConfig()
    desktop = VoraDesktop(app, config)
    desktop.start()
    if smoke_prompt:
        QtCore.QTimer.singleShot(1200, lambda: desktop.bar.submit_text(smoke_prompt))
    if smoke_seconds:
        def _finish_smoke() -> None:
            if smoke_prompt:
                panel = desktop.bar.panel
                for index in range(panel.messages.count()):
                    widget = panel.messages.itemAt(index).widget()
                    if widget is not None:
                        print(
                            f"[smoke] bubble role={widget.property('role')!r} "
                            f"text={widget.text()!r}",
                            flush=True,
                        )
                print(f"[smoke] phase={panel.phase.text()!r}", flush=True)
            app.quit()

        QtCore.QTimer.singleShot(smoke_seconds * 1000, _finish_smoke)
    return app.exec()
