"""Native VORA settings window with nine sections wired to the backend API."""

from __future__ import annotations

import json
from typing import Any, Callable

from PySide6 import QtCore, QtGui, QtWidgets

from .api_client import ApiClient
from .config import DesktopConfig
from .theme import settings_stylesheet
from .workers import CallWorker


class RegisterAppDialog(QtWidgets.QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Register application")
        self.setMinimumWidth(420)
        form = QtWidgets.QFormLayout(self)
        self.name = QtWidgets.QLineEdit()
        self.executable = QtWidgets.QLineEdit()
        self.executable.setPlaceholderText(r"C:\Tools\mytool.exe or Package!App")
        self.aliases = QtWidgets.QLineEdit()
        self.aliases.setPlaceholderText("comma separated")
        self.app_type = QtWidgets.QComboBox()
        self.app_type.addItems(["win32", "shortcut", "uwp"])
        form.addRow("Name", self.name)
        form.addRow("Executable / ID", self.executable)
        form.addRow("Aliases", self.aliases)
        form.addRow("Type", self.app_type)
        buttons = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.StandardButton.Ok
            | QtWidgets.QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def payload(self) -> dict[str, Any]:
        return {
            "name": self.name.text().strip(),
            "executable": self.executable.text().strip(),
            "aliases": [a.strip() for a in self.aliases.text().split(",") if a.strip()],
            "application_type": self.app_type.currentText(),
        }


class SettingsWindow(QtWidgets.QMainWindow):
    """Separate, non-modal settings window."""

    theme_changed = QtCore.Signal(str)
    settings_updated = QtCore.Signal(dict)
    overlay_toggled = QtCore.Signal(bool)

    def __init__(self, client: ApiClient, config: DesktopConfig, parent=None) -> None:
        super().__init__(parent)
        self.client = client
        self.config = config
        self._workers: set[CallWorker] = set()
        self._settings: dict[str, Any] = {}
        self._metrics_timer = QtCore.QTimer(self)
        self._metrics_timer.setInterval(2000)
        self._metrics_timer.timeout.connect(self._refresh_metrics)

        self.setWindowTitle("VORA Settings")
        self.resize(780, 580)
        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        layout = QtWidgets.QVBoxLayout(central)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(8)

        header = QtWidgets.QHBoxLayout()
        title = QtWidgets.QLabel("VORA Settings")
        title.setStyleSheet("font-size: 16px; font-weight: 600;")
        header.addWidget(title)
        header.addStretch(1)
        self.status = QtWidgets.QLabel("")
        self.status.setObjectName("muted")
        header.addWidget(self.status)
        layout.addLayout(header)

        self.tabs = QtWidgets.QTabWidget()
        layout.addWidget(self.tabs, 1)

        self._build_general()
        self._build_ai()
        self._build_voice()
        self._build_applications()
        self._build_security()
        self._build_memory()
        self._build_performance()
        self._build_appearance()
        self._build_developer()

        self.tabs.currentChanged.connect(self._tab_changed)
        self.apply_theme(str(config.get("theme", "dark")))

    # -- infrastructure ---------------------------------------------
    def _async(self, fn: Callable, on_ok: Callable, on_err: Callable | None = None) -> None:
        worker = CallWorker(fn)
        worker.succeeded.connect(on_ok)
        worker.failed.connect(on_err or self._show_error)
        worker.finished.connect(lambda: self._workers.discard(worker))
        self._workers.add(worker)
        worker.start()

    def _show_error(self, error: str) -> None:
        self.status.setText(f"Error: {error}")
        self.status.setObjectName("err")
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)

    def _show_status(self, text: str) -> None:
        self.status.setText(text)
        self.status.setObjectName("ok")
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)

    def apply_theme(self, theme: str) -> None:
        self._theme = theme
        self.setStyleSheet(settings_stylesheet(theme))

    def showEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().showEvent(event)
        self.refresh_all()

    def refresh_all(self) -> None:
        self._async(self.client.settings, self._apply_settings)
        self._async(self.client.health, self._apply_health)
        self._refresh_current_tab()

    def _apply_settings(self, settings: dict[str, Any]) -> None:
        self._settings = settings or {}
        widgets = (
            self.ai_enabled,
            self.ai_url,
            self.ai_ctx,
            self.theme_combo,
            self.appearance_theme,
            self.perf_combo,
            self.confirm_toggle,
            self.offline_toggle,
            self.autonomy_combo,
            self.voice_mic,
            self.voice_model,
        )
        for widget in widgets:
            widget.blockSignals(True)
        try:
            self.ai_enabled.setChecked(bool(self._settings.get("local_ai_enabled", True)))
            self.ai_url.setText(str(self._settings.get("local_ai_url", "")))
            self.ai_ctx.setValue(int(self._settings.get("num_ctx", 2048)))
            self.theme_combo.setCurrentText(str(self._settings.get("theme", "dark")))
            self.appearance_theme.setCurrentText(str(self._settings.get("theme", "dark")))
            self.perf_combo.setCurrentText(str(self._settings.get("performance_mode", "balanced")))
            self.confirm_toggle.setChecked(bool(self._settings.get("confirm_destructive", True)))
            self.offline_toggle.setChecked(bool(self._settings.get("offline_only", True)))
            self.autonomy_combo.setCurrentText(str(self._settings.get("autonomy_policy", "balanced")))
            self.voice_mic.setText(str(self._settings.get("voice_mic", "default")))
            self.voice_model.setText(str(self._settings.get("voice_model", "")))
        finally:
            for widget in widgets:
                widget.blockSignals(False)
        self.ai_model.clear()
        self.ai_model.addItem(str(self._settings.get("local_ai_model", "")))
        self.apply_theme(str(self._settings.get("theme", self._theme)))

    def _apply_health(self, health: dict[str, Any]) -> None:
        ollama = "up" if health.get("ollama_available") else "offline"
        voice = "ready" if health.get("voice_available") else "unavailable"
        self.health_label.setText(
            f"Backend {self.client.base_url} · Ollama {ollama} · Voice {voice} · "
            f"uptime {int(health.get('uptime_seconds', 0))}s"
        )
        self.raw_health.setPlainText(json.dumps(health, indent=2, ensure_ascii=False))

    def _save_settings(self, patch: dict[str, Any]) -> None:
        self._async(
            lambda: self.client.update_settings(patch),
            lambda updated: self._settings_saved(updated),
        )

    def _settings_saved(self, updated: dict[str, Any]) -> None:
        self._settings = updated or self._settings
        self._show_status("Settings saved.")
        self.settings_updated.emit(dict(self._settings))
        self.apply_theme(str(self._settings.get("theme", self._theme)))

    # -- tabs --------------------------------------------------------
    def _tab(self, title: str) -> tuple[QtWidgets.QWidget, QtWidgets.QVBoxLayout]:
        page = QtWidgets.QWidget()
        outer = QtWidgets.QVBoxLayout(page)
        outer.setContentsMargins(12, 12, 12, 12)
        outer.setSpacing(10)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        inner = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(inner)
        layout.setContentsMargins(0, 0, 6, 0)
        layout.setSpacing(10)
        scroll.setWidget(inner)
        outer.addWidget(scroll, 1)
        self.tabs.addTab(page, title)
        return page, layout

    def _open_dashboard(self) -> None:
        QtGui.QDesktopServices.openUrl(QtCore.QUrl("http://127.0.0.1:8000/"))

    def _control(self, action: str) -> None:
        self._async(lambda: self.client.control(action), lambda res: self._show_status(f"Control: {res.get('mode')}"))

    def _estop(self, reset: bool = False) -> None:
        self._async(lambda: self.client.emergency_stop(reset), lambda res: self._show_status(str(res.get("message", "Emergency stop"))))

    # -- General -----------------------------------------------------
    def _build_general(self) -> None:
        _, layout = self._tab("General")
        box = QtWidgets.QGroupBox("Backend")
        form = QtWidgets.QFormLayout(box)
        self.health_label = QtWidgets.QLabel("checking…")
        self.health_label.setWordWrap(True)
        form.addRow("Status", self.health_label)
        form.addRow("API base", QtWidgets.QLabel(self.client.base_url))
        open_btn = QtWidgets.QPushButton("Open dashboard")
        open_btn.clicked.connect(self._open_dashboard)
        form.addRow("", open_btn)
        layout.addWidget(box)

        control = QtWidgets.QGroupBox("Computer control")
        control_layout = QtWidgets.QVBoxLayout(control)
        buttons = QtWidgets.QHBoxLayout()
        for label, action in (("Start", "start"), ("Pause", "pause"), ("Stop", "stop")):
            button = QtWidgets.QPushButton(label)
            button.clicked.connect(lambda _=False, a=action: self._control(a))
            buttons.addWidget(button)
        estop = QtWidgets.QPushButton("Emergency stop")
        estop.setObjectName("danger")
        estop.clicked.connect(lambda: self._estop(False))
        resume = QtWidgets.QPushButton("Resume")
        resume.clicked.connect(lambda: self._estop(True))
        buttons.addWidget(estop)
        buttons.addWidget(resume)
        buttons.addStretch(1)
        control_layout.addLayout(buttons)
        layout.addWidget(control)

        appearance = QtWidgets.QGroupBox("Appearance")
        appearance_form = QtWidgets.QFormLayout(appearance)
        self.theme_combo = QtWidgets.QComboBox()
        self.theme_combo.addItems(["dark", "light"])
        self.theme_combo.currentTextChanged.connect(self._theme_selected)
        appearance_form.addRow("Theme", self.theme_combo)
        layout.addWidget(appearance)
        layout.addStretch(1)

    def _theme_selected(self, theme: str) -> None:
        for combo in (self.theme_combo, self.appearance_theme):
            if combo.currentText() != theme:
                combo.blockSignals(True)
                combo.setCurrentText(theme)
                combo.blockSignals(False)
        self.apply_theme(theme)
        self.theme_changed.emit(theme)
        self._save_settings({"theme": theme})

    # -- AI ----------------------------------------------------------
    def _build_ai(self) -> None:
        _, layout = self._tab("AI Models / Ollama")
        box = QtWidgets.QGroupBox("Local AI")
        form = QtWidgets.QFormLayout(box)
        self.ai_enabled = QtWidgets.QCheckBox("Enable local AI")
        self.ai_enabled.toggled.connect(lambda value: self._save_settings({"local_ai_enabled": value}))
        form.addRow(self.ai_enabled)
        model_row = QtWidgets.QHBoxLayout()
        self.ai_model = QtWidgets.QComboBox()
        self.ai_model.setMinimumWidth(240)
        apply_model = QtWidgets.QPushButton("Use model")
        apply_model.clicked.connect(lambda: self._save_settings({"local_ai_model": self.ai_model.currentText()}))
        refresh_models = QtWidgets.QPushButton("Refresh")
        refresh_models.clicked.connect(self._refresh_models)
        model_row.addWidget(self.ai_model, 1)
        model_row.addWidget(apply_model)
        model_row.addWidget(refresh_models)
        form.addRow("Model", model_row)
        self.ai_url = QtWidgets.QLineEdit()
        apply_url = QtWidgets.QPushButton("Apply")
        apply_url.clicked.connect(lambda: self._save_settings({"local_ai_url": self.ai_url.text().strip()}))
        url_row = QtWidgets.QHBoxLayout()
        url_row.addWidget(self.ai_url, 1)
        url_row.addWidget(apply_url)
        form.addRow("Ollama URL", url_row)
        self.ai_ctx = QtWidgets.QSpinBox()
        self.ai_ctx.setRange(512, 32768)
        self.ai_ctx.setSingleStep(512)
        apply_ctx = QtWidgets.QPushButton("Apply")
        apply_ctx.clicked.connect(lambda: self._save_settings({"num_ctx": self.ai_ctx.value()}))
        ctx_row = QtWidgets.QHBoxLayout()
        ctx_row.addWidget(self.ai_ctx)
        ctx_row.addWidget(apply_ctx)
        ctx_row.addStretch(1)
        form.addRow("Context window", ctx_row)
        layout.addWidget(box)

        test_box = QtWidgets.QGroupBox("Ask the model (no actions executed)")
        test_layout = QtWidgets.QVBoxLayout(test_box)
        self.ai_prompt = QtWidgets.QLineEdit()
        self.ai_prompt.setPlaceholderText("Explain what VORA is in one sentence.")
        self.ai_answer = QtWidgets.QLabel("")
        self.ai_answer.setWordWrap(True)
        ask = QtWidgets.QPushButton("Ask")
        ask.clicked.connect(self._ask_model)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.ai_prompt, 1)
        row.addWidget(ask)
        test_layout.addLayout(row)
        test_layout.addWidget(self.ai_answer)
        layout.addWidget(test_box)
        layout.addStretch(1)

    def _refresh_models(self) -> None:
        def done(result: dict[str, Any]) -> None:
            current = self.ai_model.currentText()
            self.ai_model.clear()
            models = list(result.get("models") or [])
            if current and current not in models:
                models.insert(0, current)
            self.ai_model.addItems(models)
            if not models:
                self.ai_model.addItem("(no models available)")

        self._async(self.client.models, done)

    def _ask_model(self) -> None:
        text = self.ai_prompt.text().strip()
        if not text:
            return
        self.ai_answer.setText("Thinking…")
        self._async(
            lambda: self.client.request(
                "POST",
                "/chat",
                json={"message": text, "execute": False, "use_ai_fallback": True},
                timeout=180,
            ),
            lambda result: self.ai_answer.setText(str(result.get("reply") or result)),
            lambda err: self.ai_answer.setText(f"Error: {err}"),
        )

    # -- Voice -------------------------------------------------------
    def _build_voice(self) -> None:
        _, layout = self._tab("Voice")
        box = QtWidgets.QGroupBox("Backends")
        form = QtWidgets.QFormLayout(box)
        self.voice_status = QtWidgets.QLabel("checking…")
        self.voice_status.setWordWrap(True)
        self.voice_mics = QtWidgets.QListWidget()
        self.voice_mics.setMaximumHeight(90)
        form.addRow("Status", self.voice_status)
        form.addRow("Microphones", self.voice_mics)
        self.voice_mic = QtWidgets.QLineEdit()
        form.addRow("Mic setting", self.voice_mic)
        self.voice_model = QtWidgets.QLineEdit()
        form.addRow("STT model", self.voice_model)
        save = QtWidgets.QPushButton("Save voice settings")
        save.clicked.connect(
            lambda: self._save_settings(
                {"voice_mic": self.voice_mic.text().strip(), "voice_model": self.voice_model.text().strip()}
            )
        )
        form.addRow("", save)
        layout.addWidget(box)

        speak_box = QtWidgets.QGroupBox("Text to speech")
        speak_layout = QtWidgets.QVBoxLayout(speak_box)
        self.speak_text = QtWidgets.QLineEdit("VORA voice check.")
        speak = QtWidgets.QPushButton("Speak")
        speak.clicked.connect(self._speak)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.speak_text, 1)
        row.addWidget(speak)
        speak_layout.addLayout(row)
        layout.addWidget(speak_box)

        stt_box = QtWidgets.QGroupBox("Push-to-talk transcription (5 s)")
        stt_layout = QtWidgets.QVBoxLayout(stt_box)
        record = QtWidgets.QPushButton("Record & transcribe")
        record.clicked.connect(self._transcribe)
        self.transcript = QtWidgets.QLabel("")
        self.transcript.setWordWrap(True)
        stt_layout.addWidget(record)
        stt_layout.addWidget(self.transcript)
        layout.addWidget(stt_box)
        layout.addStretch(1)

    def _refresh_voice(self) -> None:
        def done(status: dict[str, Any]) -> None:
            self.voice_status.setText(
                f"STT {status.get('stt_backend')} · TTS {status.get('tts_backend')} · "
                f"available stt={status.get('stt_available')} tts={status.get('tts_available')}"
            )
            self.voice_mics.clear()
            for mic in status.get("mics") or []:
                self.voice_mics.addItem(str(mic))

        self._async(self.client.voice_status, done)

    def _speak(self) -> None:
        text = self.speak_text.text().strip()
        if not text:
            return
        self._async(
            lambda: self.client.speak(text),
            lambda result: self._show_status(f"Speech: {result.get('backend') or result.get('error') or 'ok'}"),
        )

    def _transcribe(self) -> None:
        self.transcript.setText("Listening for 5 seconds…")
        self._async(
            lambda: self.client.request("POST", "/voice/transcribe", json={"duration_seconds": 5}, timeout=120),
            lambda result: self.transcript.setText(str(result.get("text") or result.get("error") or result)),
        )

    # -- Applications ------------------------------------------------
    def _build_applications(self) -> None:
        _, layout = self._tab("Applications")
        box = QtWidgets.QGroupBox("Installed applications")
        box_layout = QtWidgets.QVBoxLayout(box)
        row = QtWidgets.QHBoxLayout()
        self.app_search = QtWidgets.QLineEdit()
        self.app_search.setPlaceholderText("Search applications…")
        self.app_search.textChanged.connect(self._filter_apps)
        refresh = QtWidgets.QPushButton("Refresh discovery")
        refresh.clicked.connect(self._refresh_applications)
        register = QtWidgets.QPushButton("Register…")
        register.clicked.connect(self._register_app)
        row.addWidget(self.app_search, 1)
        row.addWidget(refresh)
        row.addWidget(register)
        box_layout.addLayout(row)
        self.app_list = QtWidgets.QListWidget()
        self.app_list.setMinimumHeight(180)
        box_layout.addWidget(self.app_list)
        launch = QtWidgets.QPushButton("Launch selected")
        launch.clicked.connect(self._launch_app)
        box_layout.addWidget(launch)
        layout.addWidget(box)

        running_box = QtWidgets.QGroupBox("Running processes")
        running_layout = QtWidgets.QVBoxLayout(running_box)
        self.running_list = QtWidgets.QListWidget()
        self.running_list.setMinimumHeight(140)
        running_layout.addWidget(self.running_list)
        buttons = QtWidgets.QHBoxLayout()
        running_refresh = QtWidgets.QPushButton("Refresh")
        running_refresh.clicked.connect(self._refresh_running)
        close = QtWidgets.QPushButton("Close selected")
        close.clicked.connect(self._close_running)
        buttons.addWidget(running_refresh)
        buttons.addWidget(close)
        buttons.addStretch(1)
        running_layout.addLayout(buttons)
        layout.addWidget(running_box)
        self._apps: list[dict[str, Any]] = []

    def _refresh_applications(self) -> None:
        self._async(self.client.applications, self._apps_loaded)

    def _apps_loaded(self, result: dict[str, Any]) -> None:
        self._apps = list(result.get("applications") or [])
        self._filter_apps()

    def _filter_apps(self) -> None:
        query = self.app_search.text().strip().lower()
        self.app_list.clear()
        for app in self._apps:
            name = str(app.get("display_name") or "")
            if query and query not in name.lower():
                continue
            item = QtWidgets.QListWidgetItem(f"{name}  ·  {app.get('application_type', '')}")
            item.setData(QtCore.Qt.ItemDataRole.UserRole, app)
            self.app_list.addItem(item)

    def _launch_app(self) -> None:
        item = self.app_list.currentItem()
        if item is None:
            return
        app = item.data(QtCore.Qt.ItemDataRole.UserRole) or {}
        self._async(
            lambda: self.client.open_app(str(app.get("display_name"))),
            lambda res: self._show_status(f"Launch verified={res.get('verified')}"),
        )

    def _register_app(self) -> None:
        dialog = RegisterAppDialog(self)
        if dialog.exec() != QtWidgets.QDialog.DialogCode.Accepted:
            return
        payload = dialog.payload()
        if not payload["name"] or not payload["executable"]:
            return
        self._async(
            lambda: self.client.request("POST", "/applications/register", json=payload, timeout=60),
            lambda _res: (self._show_status("Application registered."), self._refresh_applications()),
        )

    def _refresh_running(self) -> None:
        def done(result: dict[str, Any]) -> None:
            self.running_list.clear()
            for app in result.get("apps") or []:
                item = QtWidgets.QListWidgetItem(
                    f"{app.get('name')} · PID {app.get('pid')} · {app.get('window_title') or app.get('exe') or ''}"
                )
                item.setData(QtCore.Qt.ItemDataRole.UserRole, app)
                self.running_list.addItem(item)

        self._async(self.client.running_apps, done)

    def _close_running(self) -> None:
        item = self.running_list.currentItem()
        if item is None:
            return
        app = item.data(QtCore.Qt.ItemDataRole.UserRole) or {}
        confirm = QtWidgets.QMessageBox.question(
            self,
            "Close application",
            f"Close {app.get('name')} (PID {app.get('pid')})? Unsaved work may be lost.",
        )
        if confirm != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        self._async(
            lambda: self.client.close_app(str(app.get("name")), pid=app.get("pid")),
            lambda res: (self._show_status(f"Close verified={res.get('verified')}"), self._refresh_running()),
        )

    # -- Security ----------------------------------------------------
    def _build_security(self) -> None:
        _, layout = self._tab("Security")
        box = QtWidgets.QGroupBox("Execution safety")
        form = QtWidgets.QFormLayout(box)
        self.security_status = QtWidgets.QLabel("checking…")
        form.addRow("Status", self.security_status)
        self.confirm_toggle = QtWidgets.QCheckBox("Confirm destructive actions")
        self.confirm_toggle.toggled.connect(lambda value: self._save_settings({"confirm_destructive": value}))
        form.addRow(self.confirm_toggle)
        self.offline_toggle = QtWidgets.QCheckBox("Offline only (AI must be local)")
        self.offline_toggle.toggled.connect(lambda value: self._save_settings({"offline_only": value}))
        form.addRow(self.offline_toggle)
        self.autonomy_combo = QtWidgets.QComboBox()
        self.autonomy_combo.addItems(["supervised", "balanced", "trusted_autonomy"])
        self.autonomy_combo.currentTextChanged.connect(
            lambda value: self._save_settings({"autonomy_policy": value})
        )
        form.addRow("Autonomy policy", self.autonomy_combo)
        autonomy_hint = QtWidgets.QLabel(
            "supervised: approve every sensitive action · "
            "balanced: routine actions run, important ones ask · "
            "trusted_autonomy: authorize a whole task once"
        )
        autonomy_hint.setObjectName("muted")
        autonomy_hint.setWordWrap(True)
        form.addRow("", autonomy_hint)
        layout.addWidget(box)

        allow_box = QtWidgets.QGroupBox("Allowlisted actions")
        allow_layout = QtWidgets.QVBoxLayout(allow_box)
        self.allow_list = QtWidgets.QListWidget()
        allow_layout.addWidget(self.allow_list)
        refresh = QtWidgets.QPushButton("Refresh allowlist")
        refresh.clicked.connect(self._refresh_security)
        allow_layout.addWidget(refresh)
        layout.addWidget(allow_box)
        layout.addStretch(1)

    def _refresh_security(self) -> None:
        def done(result: dict[str, Any]) -> None:
            actions = result.get("actions") or []
            self.security_status.setText(
                f"Emergency stop: {'ACTIVE' if result.get('emergency_stop') else 'clear'} · {len(actions)} actions"
            )
            self.allow_list.clear()
            for action in actions:
                self.allow_list.addItem(
                    f"{action.get('action_id')}  ·  {action.get('permission')}  ·  {action.get('description')}"
                )

        self._async(lambda: self.client.request("GET", "/security/actions"), done)

    # -- Memory ------------------------------------------------------
    def _build_memory(self) -> None:
        _, layout = self._tab("Memory")
        box = QtWidgets.QGroupBox("SQLite memory")
        box_layout = QtWidgets.QVBoxLayout(box)
        row = QtWidgets.QHBoxLayout()
        self.memory_query = QtWidgets.QLineEdit()
        self.memory_query.setPlaceholderText("Search stored memory…")
        self.memory_category = QtWidgets.QComboBox()
        self.memory_category.addItems(
            ["", "conversations", "messages", "website_registry", "app_registry", "preferences", "generated_documents", "task_history"]
        )
        search = QtWidgets.QPushButton("Search")
        search.clicked.connect(self._search_memory)
        row.addWidget(self.memory_query, 1)
        row.addWidget(self.memory_category)
        row.addWidget(search)
        box_layout.addLayout(row)
        self.memory_list = QtWidgets.QListWidget()
        self.memory_list.setMinimumHeight(220)
        box_layout.addWidget(self.memory_list)
        delete = QtWidgets.QPushButton("Delete selected")
        delete.clicked.connect(self._delete_memory)
        box_layout.addWidget(delete)
        layout.addWidget(box)
        layout.addStretch(1)

    def _search_memory(self) -> None:
        query = self.memory_query.text().strip()
        category = self.memory_category.currentText() or None

        def done(result: dict[str, Any]) -> None:
            self.memory_list.clear()
            for item in result.get("items") or []:
                entry = QtWidgets.QListWidgetItem(
                    f"{item.get('category')} · {item.get('title')} · {str(item.get('content'))[:120]}"
                )
                entry.setData(QtCore.Qt.ItemDataRole.UserRole, item)
                self.memory_list.addItem(entry)
            self._show_status(f"{result.get('total', 0)} memory items.")

        params: dict[str, Any] = {"q": query}
        if category:
            params["category"] = category
        self._async(lambda: self.client.request("GET", "/memory", params=params), done)

    def _delete_memory(self) -> None:
        item = self.memory_list.currentItem()
        if item is None:
            return
        data = item.data(QtCore.Qt.ItemDataRole.UserRole) or {}
        self._async(
            lambda: self.client.request(
                "DELETE",
                f"/memory/{data.get('category')}/{data.get('id')}",
            ),
            lambda _res: (self.memory_list.takeItem(self.memory_list.row(item)), self._show_status("Memory item deleted.")),
        )

    # -- Performance -------------------------------------------------
    def _build_performance(self) -> None:
        _, layout = self._tab("Performance")
        box = QtWidgets.QGroupBox("Mode")
        form = QtWidgets.QFormLayout(box)
        self.perf_combo = QtWidgets.QComboBox()
        self.perf_combo.addItems(["efficiency", "balanced", "enhanced"])
        self.perf_combo.currentTextChanged.connect(lambda value: self._save_settings({"performance_mode": value}))
        form.addRow("Performance mode", self.perf_combo)
        form.addRow("", QtWidgets.QLabel("Controls live-update cadence: efficiency 5 s / balanced 1.5 s / enhanced 1 s."))
        layout.addWidget(box)

        live = QtWidgets.QGroupBox("Live system")
        live_form = QtWidgets.QFormLayout(live)
        self.perf_cpu = QtWidgets.QLabel("–")
        self.perf_ram = QtWidgets.QLabel("–")
        self.perf_disk = QtWidgets.QLabel("–")
        self.perf_net = QtWidgets.QLabel("–")
        live_form.addRow("CPU", self.perf_cpu)
        live_form.addRow("RAM", self.perf_ram)
        live_form.addRow("Disk", self.perf_disk)
        live_form.addRow("Network", self.perf_net)
        layout.addWidget(live)
        layout.addStretch(1)

    def _refresh_metrics(self) -> None:
        def done(metrics: dict[str, Any]) -> None:
            self.perf_cpu.setText(f"{metrics.get('cpu_percent', 0)} %")
            self.perf_ram.setText(
                f"{metrics.get('ram_used_gb', 0)} / {metrics.get('ram_total_gb', 0)} GB ({metrics.get('ram_percent', 0)} %)"
            )
            self.perf_disk.setText(f"{metrics.get('disk_percent', 0)} % used")
            self.perf_net.setText(
                f"{metrics.get('net_download_kbps', 0)} KB/s down · {metrics.get('net_upload_kbps', 0)} KB/s up"
            )

        self._async(lambda: self.client.request("GET", "/system/metrics"), done)

    # -- Appearance --------------------------------------------------
    def _build_appearance(self) -> None:
        _, layout = self._tab("Appearance")
        box = QtWidgets.QGroupBox("Window")
        form = QtWidgets.QFormLayout(box)
        self.appearance_theme = QtWidgets.QComboBox()
        self.appearance_theme.addItems(["dark", "light"])
        self.appearance_theme.currentTextChanged.connect(self._theme_selected)
        form.addRow("Theme", self.appearance_theme)
        reset = QtWidgets.QPushButton("Reset bar position")
        reset.clicked.connect(self._reset_position)
        form.addRow("", reset)
        self.overlay_toggle = QtWidgets.QCheckBox("Enable desktop overlay notifications")
        self.overlay_toggle.setChecked(bool(self.config.get("overlay_enabled", False)))
        self.overlay_toggle.toggled.connect(self._overlay_changed)
        form.addRow(self.overlay_toggle)
        layout.addWidget(box)
        layout.addStretch(1)

    def _reset_position(self) -> None:
        self.config.update(bar_x=None, bar_y=None)
        self._show_status("Bar position reset; it will re-center on next show.")

    def _overlay_changed(self, enabled: bool) -> None:
        self.config.update(overlay_enabled=enabled)
        self.overlay_toggled.emit(enabled)

    # -- Developer ---------------------------------------------------
    def _build_developer(self) -> None:
        _, layout = self._tab("Developer Tools")
        conn = QtWidgets.QGroupBox("Backend connection")
        form = QtWidgets.QFormLayout(conn)
        self.api_base = QtWidgets.QLineEdit(str(self.config.get("api_base", self.client.base_url)))
        save = QtWidgets.QPushButton("Save (restart app to apply)")
        save.clicked.connect(self._save_api_base)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.api_base, 1)
        row.addWidget(save)
        form.addRow("API base URL", row)
        layout.addWidget(conn)

        health_box = QtWidgets.QGroupBox("Raw health response")
        health_layout = QtWidgets.QVBoxLayout(health_box)
        self.raw_health = QtWidgets.QPlainTextEdit()
        self.raw_health.setReadOnly(True)
        self.raw_health.setMinimumHeight(150)
        health_layout.addWidget(self.raw_health)
        refresh = QtWidgets.QPushButton("Refresh")
        refresh.clicked.connect(lambda: self._async(self.client.health, self._apply_health))
        health_layout.addWidget(refresh)
        layout.addWidget(health_box)

        activity_box = QtWidgets.QGroupBox("Recent activity")
        activity_layout = QtWidgets.QVBoxLayout(activity_box)
        self.dev_activity = QtWidgets.QListWidget()
        self.dev_activity.setMinimumHeight(140)
        activity_layout.addWidget(self.dev_activity)
        refresh_activity = QtWidgets.QPushButton("Refresh")
        refresh_activity.clicked.connect(self._refresh_activity)
        activity_layout.addWidget(refresh_activity)
        layout.addWidget(activity_box)

        footer = QtWidgets.QHBoxLayout()
        dashboard = QtWidgets.QPushButton("Open web dashboard")
        dashboard.clicked.connect(self._open_dashboard)
        footer.addWidget(dashboard)
        footer.addWidget(QtWidgets.QLabel("CLI: py -m backend.cli"))
        footer.addStretch(1)
        layout.addLayout(footer)
        layout.addStretch(1)

    def _save_api_base(self) -> None:
        self.config.update(api_base=self.api_base.text().strip())
        self._show_status("Saved. Restart the desktop app to reconnect.")

    def _refresh_activity(self) -> None:
        def done(result: dict[str, Any]) -> None:
            self.dev_activity.clear()
            for item in result.get("activities") or []:
                self.dev_activity.addItem(
                    f"{item.get('created_at', '')[:19]} · {item.get('event_type')} · {item.get('title')} · {item.get('status')}"
                )

        self._async(lambda: self.client.activities(50), done)

    # -- tab routing -------------------------------------------------
    def _tab_changed(self, _index: int) -> None:
        self._refresh_current_tab()

    def _refresh_current_tab(self) -> None:
        title = self.tabs.tabText(self.tabs.currentIndex())
        if title == "AI Models / Ollama":
            self._refresh_models()
        elif title == "Voice":
            self._refresh_voice()
        elif title == "Applications":
            self._refresh_applications()
            self._refresh_running()
        elif title == "Security":
            self._refresh_security()
        elif title == "Performance":
            self._metrics_timer.start()
            self._refresh_metrics()
        else:
            self._metrics_timer.stop()
        if title == "Developer Tools":
            self._refresh_activity()
            self._async(self.client.health, self._apply_health)
