import ctypes
from ctypes import wintypes

from desktop import hotkey


class FakeUser32:
    def __init__(self, ok=True):
        self.ok = ok
        self.calls = []

    def RegisterHotKey(self, hwnd, hotkey_id, mods, vk):  # noqa: N802 - Win32 name
        self.calls.append(("register", hwnd, hotkey_id, mods, vk))
        return 1 if self.ok else 0

    def UnregisterHotKey(self, hwnd, hotkey_id):  # noqa: N802 - Win32 name
        self.calls.append(("unregister", hwnd, hotkey_id))


def test_register_success_and_unregister(monkeypatch):
    fake = FakeUser32(True)
    monkeypatch.setattr(hotkey, "user32", fake)
    assert hotkey.register(123) is True
    assert fake.calls[0] == ("register", 123, hotkey.HOTKEY_ID, hotkey.MOD_CONTROL | hotkey.MOD_NOREPEAT, hotkey.VK_SPACE)
    hotkey.unregister(123)
    assert fake.calls[-1] == ("unregister", 123, hotkey.HOTKEY_ID)


def test_register_conflict(monkeypatch):
    monkeypatch.setattr(hotkey, "user32", FakeUser32(False))
    assert hotkey.register(1) is False


def test_unregister_without_user32(monkeypatch):
    monkeypatch.setattr(hotkey, "user32", None)
    assert hotkey.register(1) is False
    hotkey.unregister(1)


def test_is_hotkey_message():
    msg = wintypes.MSG()
    msg.message = hotkey.WM_HOTKEY
    msg.wParam = hotkey.HOTKEY_ID
    assert hotkey.is_hotkey_message(ctypes.addressof(msg))
    msg.wParam = 999
    assert not hotkey.is_hotkey_message(ctypes.addressof(msg))


def test_is_hotkey_message_rejects_bad_address():
    assert not hotkey.is_hotkey_message(0)
