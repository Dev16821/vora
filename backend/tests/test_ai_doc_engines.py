"""Unit tests for backend/engines: local_ai, web_bridge, doc_gen, voice_engine."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import requests
from docx import Document as DocxDocument

from backend.engines import doc_gen, local_ai, voice_engine, web_bridge
from backend.web_scrapping import storage


# ---------------------------------------------------------------------------
# local_ai.py tests
# ---------------------------------------------------------------------------


def test_local_ai_is_available_success(monkeypatch):
    mock_resp = MagicMock()
    mock_resp.content = b'{"models":[{"name":"llama3.2:3b"},{"name":"mistral:7b"}]}'
    mock_resp.json.return_value = {
        "models": [{"name": "llama3.2:3b"}, {"name": "mistral:7b"}]
    }
    mock_resp.raise_for_status.return_value = None
    monkeypatch.setattr(local_ai.requests, "get", lambda *a, **kw: mock_resp)

    res = local_ai.is_available()
    assert res["available"] is True
    assert res["models"] == ["llama3.2:3b", "mistral:7b"]


def test_local_ai_is_available_offline(monkeypatch):
    def raise_conn(*a, **kw):
        raise requests.ConnectionError("connection refused")

    monkeypatch.setattr(local_ai.requests, "get", raise_conn)
    res = local_ai.is_available()
    assert res["available"] is False
    assert res["models"] == []
    assert res["error"]


def test_local_ai_generate_text_passes_num_ctx_and_handles_404(monkeypatch):
    captured = {}

    def fake_post(url, json=None, timeout=None):
        captured["url"] = url
        captured["json"] = json
        resp = MagicMock()
        resp.status_code = 200
        resp.content = b'{"response":"Hello from Ollama"}'
        resp.json.return_value = {"response": "Hello from Ollama"}
        resp.raise_for_status.return_value = None
        return resp

    monkeypatch.setattr(local_ai.requests, "post", fake_post)
    res = local_ai.generate_text("Say hi", model="llama3.2:3b", num_ctx=4096)
    assert res["ok"] is True
    assert res["text"] == "Hello from Ollama"
    assert captured["json"]["options"]["num_ctx"] == 4096

    def fake_post_404(url, json=None, timeout=None):
        resp = MagicMock()
        resp.status_code = 404
        return resp

    monkeypatch.setattr(local_ai.requests, "post", fake_post_404)
    res_404 = local_ai.generate_text("Say hi", model="missing-model")
    assert res_404["ok"] is False
    assert "not installed locally" in res_404["error"]


def test_local_ai_generate_action_plan_parses_json_and_unloads(monkeypatch):
    plan_payload = {
        "intent": "create_doc",
        "steps": [
            {
                "action": "generate_document",
                "params": {"title": "Notes", "fmt": "pdf"},
                "description": "Create PDF",
            }
        ],
        "reply": "Creating your PDF.",
    }

    def fake_post(url, json=None, timeout=None):
        resp = MagicMock()
        resp.status_code = 200
        if json and json.get("keep_alive") == 0:
            resp.content = b"{}"
            resp.raise_for_status.return_value = None
            return resp
        fenced = f"```json\n{json_dumps(plan_payload)}\n```"
        resp.content = fenced.encode("utf-8")
        resp.json.return_value = {"response": fenced}
        resp.raise_for_status.return_value = None
        return resp

    json_dumps = json.dumps
    monkeypatch.setattr(local_ai.requests, "post", fake_post)

    plan = local_ai.generate_action_plan(
        "make a pdf called Notes", available_intents=["create_doc", "search_files"]
    )
    assert plan["ok"] is True
    assert plan["intent"] == "create_doc"
    assert len(plan["steps"]) == 1
    assert plan["steps"][0]["action"] == "generate_document"
    assert plan["reply"] == "Creating your PDF."

    unload_res = local_ai.unload_model("llama3.2:3b")
    assert unload_res["ok"] is True


# ---------------------------------------------------------------------------
# web_bridge.py tests
# ---------------------------------------------------------------------------


def test_web_bridge_connectivity_and_open_url(monkeypatch):
    monkeypatch.setattr(
        web_bridge.internet_connection, "check_internet_connection", lambda timeout=3.0: True
    )
    assert web_bridge.check_connectivity() == {"online": True}

    with pytest.raises(ValueError):
        web_bridge.open_url("file:///C:/Windows/System32")

    opened_urls = []
    monkeypatch.setattr(web_bridge.webbrowser, "open", lambda u: opened_urls.append(u) or True)
    res = web_bridge.open_url("https://example.com")
    assert res == {"ok": True, "url": "https://example.com"}
    assert opened_urls == ["https://example.com"]


def test_web_bridge_scrape_url_clean_and_optional_save(tmp_path, monkeypatch):
    temp_storage = tmp_path / "scraped_data.json"
    monkeypatch.setattr(storage, "STORAGE_FILE", temp_storage)

    # The HTML cleaning runs in Rust; this test covers the Python save/skip logic
    # around it.
    cleaned = {
        "final_url": "https://example.com/article",
        "title": "VORA Test Page",
        "headings": ["Main Heading", "Sub Heading"],
        "paragraphs": ["First paragraph of content.", "Second paragraph here."],
        "summary": "First paragraph of content. Second paragraph here.",
        "text": "VORA Test Page Main Heading Sub Heading First paragraph of content. Second paragraph here.",
    }
    monkeypatch.setattr(
        web_bridge, "_fetch_clean_html", lambda url, timeout=10.0: dict(cleaned)
    )

    # save=False should not create storage file
    res_nosave = web_bridge.scrape_url("https://example.com/article", save=False)
    assert res_nosave["ok"] is True
    assert res_nosave["title"] == "VORA Test Page"
    assert res_nosave["headings"] == ["Main Heading", "Sub Heading"]
    assert res_nosave["paragraphs"] == [
        "First paragraph of content.",
        "Second paragraph here.",
    ]
    assert res_nosave["saved_path"] is None
    assert not temp_storage.exists()

    # save=True should persist to local storage
    res_save = web_bridge.scrape_url("https://example.com/article", save=True)
    assert res_save["ok"] is True
    assert res_save["saved_path"] == str(temp_storage)
    assert temp_storage.exists()
    saved = web_bridge.get_saved_scrapes()
    assert len(saved) == 1
    assert saved[0]["url"] == "https://example.com/article"


# ---------------------------------------------------------------------------
# doc_gen.py tests
# ---------------------------------------------------------------------------


def test_doc_gen_fast_mode_txt_docx_pdf(tmp_path):
    out_dir = str(tmp_path / "docs")

    txt_res = doc_gen.generate_document(
        title="Meeting Notes",
        content="Line one.\n\nLine two.",
        fmt="txt",
        mode="fast",
        output_dir=out_dir,
    )
    assert txt_res["ok"] is True
    assert txt_res["format"] == "txt"
    assert Path(txt_res["path"]).read_text(encoding="utf-8").startswith("Meeting Notes")

    docx_res = doc_gen.generate_document(
        title="Project Spec",
        content="Architecture details here.",
        fmt="docx",
        mode="fast",
        output_dir=out_dir,
    )
    assert docx_res["ok"] is True
    loaded_doc = DocxDocument(docx_res["path"])
    all_text = "\n".join(p.text for p in loaded_doc.paragraphs)
    assert "Project Spec" in all_text
    assert "Architecture details here." in all_text

    pdf_res = doc_gen.generate_document(
        title="Summary Report",
        content="Quarterly summary body.",
        fmt="pdf",
        mode="fast",
        output_dir=out_dir,
    )
    assert pdf_res["ok"] is True
    pdf_bytes = Path(pdf_res["path"]).read_bytes()
    assert pdf_bytes.startswith(b"%PDF-")
    assert pdf_res["size_bytes"] > 100

    listed = doc_gen.list_documents(output_dir=out_dir)
    assert len(listed) == 3
    assert {d["format"] for d in listed} == {"txt", "docx", "pdf"}


def test_doc_gen_ai_and_research_modes(tmp_path, monkeypatch):
    out_dir = str(tmp_path / "docs")

    monkeypatch.setattr(
        doc_gen.local_ai,
        "generate_text",
        lambda **kw: {"ok": True, "text": "AI drafted paragraph.", "error": None},
    )
    ai_res = doc_gen.generate_document(
        title="AI Brief", fmt="txt", mode="ai", topic="Local AI", output_dir=out_dir
    )
    assert ai_res["ok"] is True
    assert "AI drafted paragraph." in Path(ai_res["path"]).read_text(encoding="utf-8")

    monkeypatch.setattr(
        doc_gen.web_bridge,
        "scrape_url",
        lambda url, save=True: {
            "ok": True,
            "url": url,
            "title": "Example Domain",
            "headings": ["Example Heading"],
            "paragraphs": ["Example researched paragraph."],
            "summary": "Example researched paragraph.",
            "saved_path": None,
        },
    )
    res_doc = doc_gen.generate_document(
        title="Web Research",
        fmt="txt",
        mode="research",
        url="https://example.com",
        output_dir=out_dir,
    )
    assert res_doc["ok"] is True
    text = Path(res_doc["path"]).read_text(encoding="utf-8")
    assert "Example Heading" in text
    assert "https://example.com" in text


# ---------------------------------------------------------------------------
# voice_engine.py tests
# ---------------------------------------------------------------------------


def test_voice_engine_status_and_fallbacks(monkeypatch):
    status = voice_engine.get_voice_status()
    assert set(status.keys()) >= {
        "stt_available",
        "tts_available",
        "backend",
        "mics",
        "push_to_talk",
    }
    assert status["push_to_talk"] is True

    # Invalid duration
    bad_dur = voice_engine.transcribe_audio(duration_seconds=-1)
    assert bad_dur["ok"] is False

    # Graceful fallback when STT is unavailable
    monkeypatch.setattr(voice_engine, "_detect_stt_backend", lambda **kw: (False, "none"))
    stt_res = voice_engine.transcribe_audio(duration_seconds=2.0)
    assert stt_res["ok"] is False
    assert "not available" in stt_res["error"].lower()


def test_voice_engine_speak_text_with_mock_sapi(monkeypatch):
    empty_res = voice_engine.speak_text("   ")
    assert empty_res["ok"] is False

    spoken = []

    class FakeSpeaker:
        Rate = 0
        Voice = None

        def GetVoices(self):
            return []

        def Speak(self, text):
            spoken.append(text)

    fake_win32_client = SimpleNamespace(Dispatch=lambda prog_id: FakeSpeaker())
    fake_win32com = SimpleNamespace(client=fake_win32_client)
    monkeypatch.setitem(sys.modules, "win32com", fake_win32com)
    monkeypatch.setitem(sys.modules, "win32com.client", fake_win32_client)
    monkeypatch.setattr(voice_engine, "_detect_tts_backend", lambda: (True, "windows_sapi"))

    res = voice_engine.speak_text("Hello VORA", rate=1)
    assert res == {"ok": True, "error": None, "backend": "windows_sapi"}
    assert spoken == ["Hello VORA"]
