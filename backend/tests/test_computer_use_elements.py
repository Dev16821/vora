"""Wave 2 tests: semantic UI element discovery."""

from __future__ import annotations

import pytest

from backend.engines.computer_use import elements
from backend.engines.computer_use.schemas import ElementInfo, ElementQuery


def _element(**kwargs) -> ElementInfo:
    base = {
        "name": "Search",
        "control_type": "EditControl",
        "automation_id": "_r_u_",
        "class_name": "Chrome_WidgetWin_0",
        "x": 10,
        "y": 20,
        "width": 100,
        "height": 30,
    }
    base.update(kwargs)
    return ElementInfo(**base)


def test_uia_available_is_bool():
    assert isinstance(elements.uia_available(), bool)


def test_matching_rules():
    query = ElementQuery(name="search", control_type="edit")
    assert elements.matches(_element(), query) is True
    assert elements.matches(_element(name="Chats"), query) is False
    assert elements.matches(_element(), ElementQuery(automation_id="_R_U_")) is True
    assert elements.matches(_element(), ElementQuery(automation_id="other")) is False
    assert elements.matches(_element(), ElementQuery(class_name="chrome_widget")) is True


def test_exact_and_regex_matching():
    element = _element(name="WhatsApp")
    assert elements.matches(element, ElementQuery(name="WhatsApp", match="exact")) is True
    assert elements.matches(element, ElementQuery(name="whats", match="exact")) is False
    assert elements.matches(element, ElementQuery(name="^whats.*$", match="regex")) is True
    assert elements.matches(element, ElementQuery(name="[", match="regex")) is False


def test_require_single():
    one = _element()
    assert elements.require_single([one], "search box") is one
    with pytest.raises(LookupError, match="No search box"):
        elements.require_single([], "search box")
    with pytest.raises(LookupError, match="Ambiguous"):
        elements.require_single([_element(), _element(name="Other")], "search box")


def test_element_center():
    element = _element(x=10, y=20, width=100, height=30)
    assert element.center == (60, 35)


def test_unknown_window_returns_nothing():
    assert (
        elements.find_elements(ElementQuery(name="anything"), window_title="No Such Window XYZ")
        == []
    )


def test_win32_fallback_without_uia(monkeypatch):
    monkeypatch.setattr(elements, "_uia", lambda: None)
    assert (
        elements.find_elements(ElementQuery(name="x"), window_title="No Such Window XYZ")
        == []
    )


def test_live_whatsapp_search_box():
    if not elements.uia_available():
        pytest.skip("uiautomation is not installed")
    if elements.find_window("WhatsApp") is None:
        pytest.skip("WhatsApp Desktop is not running")
    found = elements.find_elements(
        ElementQuery(automation_id="_r_u_"), window_title="WhatsApp", first_only=True
    )
    assert found, "the WhatsApp search box was not found through UIA"
    assert found[0].control_type == "EditControl"
    assert found[0].width > 0 and found[0].height > 0
