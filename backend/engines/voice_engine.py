"""Optional offline voice engine (STT & TTS) for VORA.

Supports:
- Offline STT: Vosk (if `vosk` + local model present) or whisper.cpp CLI
- Offline TTS: Windows SAPI (win32com.client), pyttsx3, or Piper CLI
- Push-to-talk default (explicit bounded capture or file transcription; never continuous)
- Lazy loading and graceful fallback when audio/models/backends are absent
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any

DEFAULT_MODEL_NAME = "vosk-small-en"
_DEFAULT_MODEL_SEARCH_DIRS = (
    Path("backend/models/voice"),
    Path("models/voice"),
    Path.home() / ".cache" / "vora" / "voice",
)
_MAX_RECORD_SECONDS = 60.0


def _module_exists(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def _find_whisper_cli() -> str | None:
    env_bin = os.environ.get("VORA_WHISPER_CLI")
    if env_bin and Path(env_bin).is_file():
        return env_bin
    for candidate in ("whisper-cli", "whisper-cli.exe", "main.exe"):
        found = shutil.which(candidate)
        if found:
            return found
    return None


def _find_piper_cli() -> str | None:
    env_bin = os.environ.get("VORA_PIPER_CLI")
    if env_bin and Path(env_bin).is_file():
        return env_bin
    return shutil.which("piper") or shutil.which("piper.exe")


def _resolve_stt_model_path(
    model_name: str = DEFAULT_MODEL_NAME, model_path: str | None = None
) -> Path | None:
    if model_path:
        candidate = Path(model_path)
        return candidate if candidate.exists() else None

    env_path = os.environ.get("VORA_STT_MODEL_PATH")
    if env_path:
        candidate = Path(env_path)
        if candidate.exists():
            return candidate

    for base in _DEFAULT_MODEL_SEARCH_DIRS:
        candidate = base / model_name
        if candidate.exists():
            return candidate
    return None


def _list_microphones() -> list[str]:
    if _module_exists("sounddevice"):
        try:
            import sounddevice as sd

            devices = sd.query_devices()
            return [
                f"{idx}: {dev.get('name', 'Microphone')}"
                for idx, dev in enumerate(devices)
                if isinstance(dev, dict) and dev.get("max_input_channels", 0) > 0
            ]
        except Exception:
            return []

    if _module_exists("pyaudio"):
        try:
            import pyaudio

            pa = pyaudio.PyAudio()
            try:
                mics: list[str] = []
                for idx in range(pa.get_device_count()):
                    info = pa.get_device_info_by_index(idx)
                    if info.get("maxInputChannels", 0) > 0:
                        mics.append(f"{idx}: {info.get('name', 'Microphone')}")
                return mics
            finally:
                pa.terminate()
        except Exception:
            return []

    return []


def _detect_stt_backend(
    model_name: str = DEFAULT_MODEL_NAME, model_path: str | None = None
) -> tuple[bool, str]:
    has_vosk = _module_exists("vosk")
    resolved_model = _resolve_stt_model_path(model_name, model_path)
    if has_vosk and resolved_model is not None and resolved_model.is_dir():
        return True, "vosk"

    whisper_cli = _find_whisper_cli()
    if whisper_cli and resolved_model is not None and resolved_model.is_file():
        return True, "whisper.cpp"

    if has_vosk:
        return False, "vosk (model missing)"
    if whisper_cli:
        return False, "whisper.cpp (model missing)"
    return False, "none"


def _detect_tts_backend() -> tuple[bool, str]:
    if _module_exists("win32com.client"):
        return True, "windows_sapi"
    if _module_exists("pyttsx3"):
        return True, "pyttsx3"
    if _find_piper_cli() and os.environ.get("VORA_PIPER_MODEL"):
        return True, "piper"
    return False, "none"


def get_voice_status() -> dict[str, Any]:
    """Return lazy offline voice capability status without loading heavy models."""
    stt_ok, stt_backend = _detect_stt_backend()
    tts_ok, tts_backend = _detect_tts_backend()
    mics = _list_microphones()
    combined_backend = f"stt:{stt_backend}|tts:{tts_backend}"
    return {
        "stt_available": stt_ok,
        "tts_available": tts_ok,
        "backend": combined_backend,
        "stt_backend": stt_backend,
        "tts_backend": tts_backend,
        "mics": mics,
        "push_to_talk": True,
    }


def _record_push_to_talk_wav(
    duration_seconds: float, mic_index: int | None = None
) -> Path:
    if not _module_exists("sounddevice"):
        raise RuntimeError(
            "Audio capture library (sounddevice) is not installed; "
            "provide audio_path or install sounddevice."
        )
    import sounddevice as sd

    sample_rate = 16000
    frames = int(duration_seconds * sample_rate)
    recording = sd.rec(
        frames,
        samplerate=sample_rate,
        channels=1,
        dtype="int16",
        device=mic_index,
    )
    sd.wait()

    tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    tmp_path = Path(tmp.name)
    tmp.close()
    with wave.open(str(tmp_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(recording.tobytes())
    return tmp_path


def _transcribe_with_vosk(wav_path: Path, model_dir: Path) -> str:
    import vosk

    vosk.SetLogLevel(-1)
    model = vosk.Model(str(model_dir))
    with wave.open(str(wav_path), "rb") as wf:
        recognizer = vosk.KaldiRecognizer(model, wf.getframerate())
        parts: list[str] = []
        while True:
            data = wf.readframes(4000)
            if not data:
                break
            if recognizer.AcceptWaveform(data):
                res = json.loads(recognizer.Result())
                if res.get("text"):
                    parts.append(res["text"])
        final = json.loads(recognizer.FinalResult())
        if final.get("text"):
            parts.append(final["text"])
    return " ".join(parts).strip()


def _transcribe_with_whisper_cpp(
    wav_path: Path, whisper_cli: str, model_file: Path
) -> str:
    proc = subprocess.run(
        [whisper_cli, "-m", str(model_file), "-f", str(wav_path), "-nt"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "whisper.cpp failed")
    return proc.stdout.strip()


def transcribe_audio(
    duration_seconds: float = 5.0,
    audio_path: str | None = None,
    model_name: str = DEFAULT_MODEL_NAME,
    mic_index: int | None = None,
    model_path: str | None = None,
) -> dict[str, Any]:
    """Transcribe a WAV file or push-to-talk microphone capture offline."""
    if audio_path is None:
        if (
            isinstance(duration_seconds, bool)
            or not isinstance(duration_seconds, (int, float))
            or duration_seconds <= 0
            or duration_seconds > _MAX_RECORD_SECONDS
        ):
            return {
                "ok": False,
                "text": "",
                "error": f"duration_seconds must be between 0 and {_MAX_RECORD_SECONDS}.",
            }

    stt_ok, stt_backend = _detect_stt_backend(model_name=model_name, model_path=model_path)
    if not stt_ok:
        return {
            "ok": False,
            "text": "",
            "error": (
                f"Offline STT is not available (backend={stt_backend}). "
                "Install vosk + local model or configure whisper.cpp."
            ),
        }

    resolved_model = _resolve_stt_model_path(model_name=model_name, model_path=model_path)
    if resolved_model is None:
        return {
            "ok": False,
            "text": "",
            "error": f"STT model '{model_name}' not found locally.",
        }

    cleanup_wav: Path | None = None
    try:
        if audio_path is not None:
            wav_path = Path(audio_path)
            if not wav_path.is_file():
                return {
                    "ok": False,
                    "text": "",
                    "error": f"Audio file not found: {audio_path}",
                }
        else:
            cleanup_wav = _record_push_to_talk_wav(duration_seconds, mic_index=mic_index)
            wav_path = cleanup_wav

        if stt_backend == "vosk":
            text = _transcribe_with_vosk(wav_path, resolved_model)
        else:
            whisper_cli = _find_whisper_cli()
            if not whisper_cli:
                return {"ok": False, "text": "", "error": "whisper.cpp CLI not found."}
            text = _transcribe_with_whisper_cpp(wav_path, whisper_cli, resolved_model)

        return {"ok": True, "text": text, "error": None}
    except Exception as exc:
        return {"ok": False, "text": "", "error": str(exc)}
    finally:
        if cleanup_wav is not None and cleanup_wav.exists():
            try:
                cleanup_wav.unlink()
            except OSError:
                pass


def speak_text(
    text: str, rate: int | None = None, voice: str | None = None
) -> dict[str, Any]:
    """Speak text offline using Windows SAPI, pyttsx3, or Piper CLI."""
    if not isinstance(text, str) or not text.strip():
        return {"ok": False, "error": "Text cannot be empty."}

    clean_text = text.strip()
    tts_ok, tts_backend = _detect_tts_backend()
    if not tts_ok:
        return {
            "ok": False,
            "error": "Offline TTS backend is not available on this system.",
        }

    if tts_backend == "windows_sapi":
        pythoncom_mod = None
        initialized = False
        try:
            import win32com.client

            try:
                import pythoncom

                pythoncom_mod = pythoncom
                pythoncom.CoInitialize()
                initialized = True
            except Exception:
                pass

            speaker = win32com.client.Dispatch("SAPI.SpVoice")
            if isinstance(rate, int):
                speaker.Rate = max(-10, min(10, rate))
            if voice:
                for token in speaker.GetVoices():
                    if voice.lower() in token.GetDescription().lower():
                        speaker.Voice = token
                        break
            speaker.Speak(clean_text)
            return {"ok": True, "error": None, "backend": "windows_sapi"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        finally:
            if initialized and pythoncom_mod is not None:
                try:
                    pythoncom_mod.CoUninitialize()
                except Exception:
                    pass

    if tts_backend == "pyttsx3":
        try:
            import pyttsx3

            engine = pyttsx3.init()
            if isinstance(rate, int):
                engine.setProperty("rate", rate)
            engine.say(clean_text)
            engine.runAndWait()
            return {"ok": True, "error": None, "backend": "pyttsx3"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    piper_cli = _find_piper_cli()
    piper_model = os.environ.get("VORA_PIPER_MODEL", "")
    if piper_cli and piper_model:
        try:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                out_wav = Path(tmp.name)
            try:
                proc = subprocess.run(
                    [piper_cli, "--model", piper_model, "--output_file", str(out_wav)],
                    input=clean_text,
                    text=True,
                    capture_output=True,
                    timeout=30,
                    check=False,
                )
                if proc.returncode != 0:
                    return {"ok": False, "error": proc.stderr.strip() or "Piper failed."}
                return {"ok": True, "error": None, "backend": "piper"}
            finally:
                if out_wav.exists():
                    out_wav.unlink(missing_ok=True)
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    return {"ok": False, "error": "No offline TTS backend succeeded."}
