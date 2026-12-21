"""Optional local Ollama HTTP client for VORA.

Provides lazy availability checks, configurable model and context length
(num_ctx), model unloading/release, text generation, and structured JSON
action-plan generation with graceful offline fallback.

Never auto-downloads models and never blocks deterministic operations.
"""

from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urlparse

import requests

DEFAULT_BASE_URL = "http://127.0.0.1:11434"
DEFAULT_MODEL = "llama3.2:3b"
DEFAULT_NUM_CTX = 2048
_CHECK_TIMEOUT = 2.0
_GENERATE_TIMEOUT = 30.0


def _normalize_base_url(base_url: str | None) -> str:
    raw = (base_url or DEFAULT_BASE_URL).strip().rstrip("/")
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError(f"Invalid Ollama base_url: {base_url!r}")
    return raw


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
        text = text.strip()
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    match = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if match:
        parsed = json.loads(match.group(0))
        if isinstance(parsed, dict):
            return parsed
    raise ValueError("Model response did not contain a valid JSON object.")


def is_available(base_url: str = DEFAULT_BASE_URL) -> dict[str, Any]:
    """Lazily check whether the local Ollama server is reachable and list models."""
    try:
        url = _normalize_base_url(base_url)
    except ValueError as exc:
        return {"available": False, "models": [], "error": str(exc)}

    try:
        resp = requests.get(f"{url}/api/tags", timeout=_CHECK_TIMEOUT)
        resp.raise_for_status()
        payload = resp.json() if resp.content else {}
        raw_models = payload.get("models", []) if isinstance(payload, dict) else []
        models = [
            str(m.get("name"))
            for m in raw_models
            if isinstance(m, dict) and m.get("name")
        ]
        return {"available": True, "models": models, "error": None}
    except (requests.RequestException, ValueError) as exc:
        return {"available": False, "models": [], "error": str(exc)}


def generate_text(
    prompt: str,
    model: str = DEFAULT_MODEL,
    num_ctx: int = DEFAULT_NUM_CTX,
    base_url: str = DEFAULT_BASE_URL,
    timeout: float = _GENERATE_TIMEOUT,
) -> dict[str, Any]:
    """Generate text from a local Ollama model with configurable num_ctx."""
    if not isinstance(prompt, str) or not prompt.strip():
        return {"ok": False, "text": "", "model": model, "error": "Prompt cannot be empty."}
    if not isinstance(num_ctx, int) or num_ctx < 128:
        return {
            "ok": False,
            "text": "",
            "model": model,
            "error": "num_ctx must be an integer >= 128.",
        }

    try:
        url = _normalize_base_url(base_url)
    except ValueError as exc:
        return {"ok": False, "text": "", "model": model, "error": str(exc)}

    body = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": {"num_ctx": num_ctx},
    }

    try:
        resp = requests.post(f"{url}/api/generate", json=body, timeout=timeout)
        if resp.status_code == 404:
            return {
                "ok": False,
                "text": "",
                "model": model,
                "error": (
                    f"Model '{model}' is not installed locally. "
                    "Auto-download is disabled; pull it manually if desired."
                ),
            }
        resp.raise_for_status()
        data = resp.json() if resp.content else {}
        text = str(data.get("response", "")).strip() if isinstance(data, dict) else ""
        return {"ok": True, "text": text, "model": model, "error": None}
    except (requests.RequestException, ValueError) as exc:
        return {"ok": False, "text": "", "model": model, "error": str(exc)}


def generate_text_stream(
    prompt: str,
    model: str = DEFAULT_MODEL,
    num_ctx: int = DEFAULT_NUM_CTX,
    base_url: str = DEFAULT_BASE_URL,
    timeout: float = _GENERATE_TIMEOUT,
):
    """Yield text chunks from a local Ollama model as they arrive (NDJSON stream).

    Each item: {"ok": bool, "text": str, "done": bool, "error": str | None}.
    """
    if not isinstance(prompt, str) or not prompt.strip():
        yield {"ok": False, "text": "", "done": True, "error": "Prompt cannot be empty."}
        return
    if not isinstance(num_ctx, int) or num_ctx < 128:
        yield {"ok": False, "text": "", "done": True, "error": "num_ctx must be an integer >= 128."}
        return
    try:
        url = _normalize_base_url(base_url)
    except ValueError as exc:
        yield {"ok": False, "text": "", "done": True, "error": str(exc)}
        return

    body = {"model": model, "prompt": prompt, "stream": True, "options": {"num_ctx": num_ctx}}
    try:
        with requests.post(f"{url}/api/generate", json=body, timeout=timeout, stream=True) as resp:
            if resp.status_code == 404:
                yield {
                    "ok": False,
                    "text": "",
                    "done": True,
                    "error": (
                        f"Model '{model}' is not installed locally. "
                        "Auto-download is disabled; pull it manually if desired."
                    ),
                }
                return
            resp.raise_for_status()
            for raw_line in resp.iter_lines():
                if not raw_line:
                    continue
                try:
                    data = json.loads(raw_line)
                except ValueError:
                    continue
                chunk = str(data.get("response", "")) if isinstance(data, dict) else ""
                if chunk:
                    yield {"ok": True, "text": chunk, "done": False, "error": None}
                if isinstance(data, dict) and data.get("done"):
                    break
        yield {"ok": True, "text": "", "done": True, "error": None}
    except requests.RequestException as exc:
        yield {"ok": False, "text": "", "done": True, "error": str(exc)}


def generate_action_plan(
    query: str,
    available_intents: list[str],
    model: str = DEFAULT_MODEL,
    num_ctx: int = DEFAULT_NUM_CTX,
    base_url: str = DEFAULT_BASE_URL,
    timeout: float = _GENERATE_TIMEOUT,
) -> dict[str, Any]:
    """Generate a structured JSON action plan for an ambiguous or complex query."""
    if not isinstance(query, str) or not query.strip():
        return {
            "ok": False,
            "intent": "unknown",
            "steps": [],
            "reply": "",
            "error": "Query cannot be empty.",
        }

    intents_list = [str(i) for i in (available_intents or []) if str(i).strip()]
    prompt = (
        "You are VORA's local planning engine. Convert the user's request into a "
        "strict JSON object with keys: "
        '"intent" (string, one of the allowed intents or "unknown"), '
        '"steps" (array of objects each with "action", "params", and "description"), '
        'and "reply" (short string response for the user).\n'
        f"Allowed intents: {json.dumps(intents_list)}\n"
        f"User request: {query.strip()}\n"
        "Respond with JSON only."
    )

    try:
        url = _normalize_base_url(base_url)
    except ValueError as exc:
        return {
            "ok": False,
            "intent": "unknown",
            "steps": [],
            "reply": "",
            "error": str(exc),
        }

    body = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "options": {"num_ctx": num_ctx, "temperature": 0.1},
    }

    try:
        resp = requests.post(f"{url}/api/generate", json=body, timeout=timeout)
        if resp.status_code == 404:
            return {
                "ok": False,
                "intent": "unknown",
                "steps": [],
                "reply": "",
                "error": f"Model '{model}' is not installed locally.",
            }
        resp.raise_for_status()
        payload = resp.json() if resp.content else {}
        raw_response = str(payload.get("response", "")) if isinstance(payload, dict) else ""
        parsed = _extract_json_object(raw_response)

        intent = str(parsed.get("intent", "unknown")).strip() or "unknown"
        if intents_list and intent not in intents_list and intent != "unknown":
            intent = "unknown"

        raw_steps = parsed.get("steps", [])
        steps: list[dict[str, Any]] = []
        if isinstance(raw_steps, list):
            for item in raw_steps:
                if isinstance(item, dict):
                    steps.append(
                        {
                            "action": str(item.get("action", "")).strip(),
                            "params": item.get("params")
                            if isinstance(item.get("params"), dict)
                            else {},
                            "description": str(item.get("description", "")).strip(),
                        }
                    )

        reply = str(parsed.get("reply", "")).strip()
        return {
            "ok": True,
            "intent": intent,
            "steps": steps,
            "reply": reply,
            "error": None,
        }
    except (requests.RequestException, ValueError) as exc:
        return {
            "ok": False,
            "intent": "unknown",
            "steps": [],
            "reply": "",
            "error": str(exc),
        }


def unload_model(model: str, base_url: str = DEFAULT_BASE_URL) -> dict[str, Any]:
    """Request Ollama to unload a model from memory immediately (keep_alive=0)."""
    if not isinstance(model, str) or not model.strip():
        return {"ok": False, "model": model, "error": "Model name cannot be empty."}

    try:
        url = _normalize_base_url(base_url)
    except ValueError as exc:
        return {"ok": False, "model": model, "error": str(exc)}

    try:
        resp = requests.post(
            f"{url}/api/generate",
            json={"model": model, "keep_alive": 0},
            timeout=_CHECK_TIMEOUT,
        )
        resp.raise_for_status()
        return {"ok": True, "model": model, "error": None}
    except (requests.RequestException, ValueError) as exc:
        return {"ok": False, "model": model, "error": str(exc)}


def resolve_model(requested: str, base_url: str = DEFAULT_BASE_URL) -> str:
    """Prefer the requested model, but fall back to one that is actually installed."""
    info = is_available(base_url)
    models = [str(m) for m in info.get("models") or []]
    if not models:
        return requested
    return requested if requested in models else models[0]


class OllamaAdapter:
    """Small stateful wrapper over this module, used by the terminal CLI.

    Kept here so VORA has a single Ollama client implementation.
    """

    DEFAULT_MODEL = "qwen3-vl:2b-instruct"

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        base_url: str = DEFAULT_BASE_URL,
        num_ctx: int = DEFAULT_NUM_CTX,
    ) -> None:
        self.model = model or self.DEFAULT_MODEL
        self.base_url = base_url
        self.num_ctx = num_ctx

    def status(self) -> dict[str, Any]:
        result = is_available(self.base_url)
        models = list(result.get("models") or [])
        resolved = (
            self.model
            if self.model in models
            else (self.DEFAULT_MODEL if self.DEFAULT_MODEL in models else (models[0] if models else self.model))
        )
        return {
            "available": bool(result.get("available")),
            "model": resolved,
            "configured_model": self.model,
            "models": models,
            "error": result.get("error"),
        }

    def set_model(self, model: str) -> dict[str, Any]:
        model = model.strip()
        if not model:
            return {"ok": False, "model": "", "error": "Model name cannot be empty."}
        status = self.status()
        if status["available"] and model not in status["models"]:
            return {
                "ok": False,
                "model": model,
                "error": (
                    f"Model '{model}' is not downloaded. "
                    f"Available models: {', '.join(status['models'])}"
                ),
            }
        self.model = model
        return {"ok": True, "model": model, "error": None}

    def generate(self, prompt: str) -> dict[str, Any]:
        if not isinstance(prompt, str) or not prompt.strip():
            return {"ok": False, "text": "", "model": self.model, "error": "Prompt cannot be empty."}
        return generate_text(
            prompt=prompt.strip(),
            model=self.model,
            num_ctx=self.num_ctx,
            base_url=self.base_url,
        )
