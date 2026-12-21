from desktop.config import DesktopConfig
from desktop.settings_window import SettingsWindow

BASE_SETTINGS = {
    "local_ai_enabled": True,
    "local_ai_model": "model-a",
    "local_ai_url": "http://127.0.0.1:11434",
    "num_ctx": 2048,
    "theme": "dark",
    "performance_mode": "balanced",
    "confirm_destructive": True,
    "offline_only": True,
    "autonomy_policy": "balanced",
    "voice_mic": "default",
    "voice_model": "vosk-small-en",
}


class FakeClient:
    base_url = "http://127.0.0.1:8000/api"

    def __init__(self) -> None:
        self.settings_data = dict(BASE_SETTINGS)
        self.updates: list[dict] = []
        self.requests: list[tuple] = []

    def settings(self):
        return dict(self.settings_data)

    def health(self):
        return {"ollama_available": True, "voice_available": True, "uptime_seconds": 5}

    def models(self):
        return {"available": True, "models": ["model-a", "model-b"], "selected": "model-a", "url": "x"}

    def voice_status(self):
        return {
            "stt_backend": "none",
            "tts_backend": "windows_sapi",
            "stt_available": False,
            "tts_available": True,
            "mics": ["0: Test Mic"],
        }

    def update_settings(self, patch):
        self.settings_data.update(patch)
        self.updates.append(dict(patch))
        return dict(self.settings_data)

    def request(self, method, path, **kwargs):
        self.requests.append((method, path, kwargs))
        if path == "/security/actions":
            return {"emergency_stop": False, "actions": [{"action_id": "open_app", "permission": "safe", "description": "Open"}]}
        if path == "/memory":
            return {"items": [{"id": "m1", "category": "messages", "title": "hi", "content": "hello"}], "total": 1}
        return {}


def _window(tmp_path, qapp):
    client = FakeClient()
    window = SettingsWindow(client, DesktopConfig(tmp_path / "desktop.json"))
    # Run worker callbacks synchronously in tests.
    window._async = lambda fn, ok, err=None: ok(fn())
    return window, client


def test_nine_tabs(tmp_path, qapp):
    window, _ = _window(tmp_path, qapp)
    titles = [window.tabs.tabText(i) for i in range(window.tabs.count())]
    assert titles == [
        "General",
        "AI Models / Ollama",
        "Voice",
        "Applications",
        "Security",
        "Memory",
        "Performance",
        "Appearance",
        "Developer Tools",
    ]
    window.deleteLater()


def test_populating_does_not_save(tmp_path, qapp):
    window, client = _window(tmp_path, qapp)
    window.refresh_all()
    assert client.updates == []
    assert window.theme_combo.currentText() == "dark"
    assert window.ai_url.text() == "http://127.0.0.1:11434"
    window.deleteLater()


def test_performance_mode_saved(tmp_path, qapp):
    window, client = _window(tmp_path, qapp)
    window.refresh_all()
    window.perf_combo.setCurrentText("efficiency")
    assert client.updates[-1] == {"performance_mode": "efficiency"}
    window.deleteLater()


def test_autonomy_policy_saved(tmp_path, qapp):
    window, client = _window(tmp_path, qapp)
    window.refresh_all()
    assert window.autonomy_combo.currentText() == "balanced"
    window.autonomy_combo.setCurrentText("trusted_autonomy")
    assert client.updates[-1] == {"autonomy_policy": "trusted_autonomy"}
    window.deleteLater()


def test_theme_change_applies_and_emits(tmp_path, qapp):
    window, client = _window(tmp_path, qapp)
    window.refresh_all()
    seen = []
    window.theme_changed.connect(seen.append)
    window.theme_combo.setCurrentText("light")
    assert seen == ["light"]
    assert client.updates[-1] == {"theme": "light"}
    assert window.appearance_theme.currentText() == "light"
    window.deleteLater()


def test_overlay_toggle_persists(tmp_path, qapp):
    window, _ = _window(tmp_path, qapp)
    seen = []
    window.overlay_toggled.connect(seen.append)
    window.overlay_toggle.setChecked(True)
    assert seen == [True]
    assert window.config.get("overlay_enabled") is True
    window.deleteLater()


def test_memory_search_and_security_allowlist(tmp_path, qapp):
    window, client = _window(tmp_path, qapp)
    window.refresh_all()
    window.memory_query.setText("hello")
    window._search_memory()
    assert ("GET", "/memory", {"params": {"q": "hello"}}) in client.requests
    assert window.memory_list.count() == 1

    window._refresh_security()
    assert window.allow_list.count() == 1
    window.deleteLater()
