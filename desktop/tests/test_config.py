from desktop.config import DEFAULTS, DesktopConfig


def test_defaults_without_file(tmp_path):
    config = DesktopConfig(tmp_path / "desktop.json")
    assert config.get("theme") == "dark"
    assert config.get("bar_x") is None
    assert config.as_dict()["api_base"] == DEFAULTS["api_base"]


def test_update_persists_and_reloads(tmp_path):
    path = tmp_path / "nested" / "desktop.json"
    config = DesktopConfig(path)
    config.update(bar_x=120, bar_y=64, theme="light")
    assert path.is_file()

    reloaded = DesktopConfig(path)
    assert reloaded.get("bar_x") == 120
    assert reloaded.get("bar_y") == 64
    assert reloaded.get("theme") == "light"


def test_corrupt_file_falls_back_to_defaults(tmp_path):
    path = tmp_path / "desktop.json"
    path.write_text("{not json", encoding="utf-8")
    config = DesktopConfig(path)
    assert config.get("theme") == "dark"
