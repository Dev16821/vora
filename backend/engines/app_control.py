"""Offline-first Windows application control engine for VORA."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
import webbrowser
from pathlib import Path
from typing import Any, Optional

import psutil

try:
    import winreg
except ImportError:  # pragma: no cover - non-Windows platforms
    winreg = None  # type: ignore[assignment]

_UNSAFE_CHARS_RE = re.compile(r"[&|;<>^`$\r\n]")
_SAFE_PROC_NAME_RE = re.compile(r"^[A-Za-z0-9_. -]+$")

PROTECTED_SYSTEM_PROCESSES: frozenset[str] = frozenset(
    {
        "system",
        "registry",
        "smss.exe",
        "csrss.exe",
        "wininit.exe",
        "services.exe",
        "lsass.exe",
        "svchost.exe",
        "winlogon.exe",
        "dwm.exe",
        "fontdrvhost.exe",
        "explorer.exe",
    }
)

KNOWN_APP_ALIASES: dict[str, list[str]] = {
    "notepad": ["notepad.exe"],
    "calculator": ["calc.exe"],
    "calc": ["calc.exe"],
    "paint": ["mspaint.exe"],
    "mspaint": ["mspaint.exe"],
    "explorer": ["explorer.exe"],
    "file explorer": ["explorer.exe"],
    "terminal": ["wt.exe", "powershell.exe"],
    "windows terminal": ["wt.exe"],
    "powershell": ["powershell.exe"],
    "cmd": ["cmd.exe"],
    "command prompt": ["cmd.exe"],
    "task manager": ["taskmgr.exe"],
    "taskmgr": ["taskmgr.exe"],
    "snipping tool": ["SnippingTool.exe"],
    "control panel": ["control.exe"],
    "edge": ["msedge.exe"],
    "microsoft edge": ["msedge.exe"],
    "chrome": ["chrome.exe"],
    "google chrome": ["chrome.exe"],
    "firefox": ["firefox.exe"],
    "vscode": ["Code.exe", "code.cmd"],
    "vs code": ["Code.exe", "code.cmd"],
    "visual studio code": ["Code.exe", "code.cmd"],
    "code": ["Code.exe", "code.cmd"],
    "word": ["WINWORD.EXE"],
    "excel": ["EXCEL.EXE"],
    "powerpoint": ["POWERPNT.EXE"],
    "spotify": ["Spotify.exe"],
    "discord": ["Discord.exe"],
    "vlc": ["vlc.exe"],
    "obs": ["obs64.exe"],
    "camera": ["WindowsCamera.exe"],
}

# Generic browser phrases that must resolve to the system default browser.
GENERIC_BROWSER_ALIASES: frozenset[str] = frozenset(
    {"browser", "web browser", "default browser", "internet browser"}
)

_GENERIC_APP_KEY_PREFIXES: tuple[str, ...] = (
    "my ",
    "the ",
    "a ",
    "an ",
    "default ",
    "web ",
    "internet ",
)


def normalize_generic_app_key(key: str) -> str:
    """Normalize a generic app phrase by stripping possessives and qualifiers.

    Examples: ``my browser`` -> ``browser``, ``the default web browser`` ->
    ``browser``, ``brave browser`` -> ``brave browser``.
    """
    normalized = " ".join(str(key).casefold().split())
    changed = True
    while changed:
        changed = False
        for prefix in _GENERIC_APP_KEY_PREFIXES:
            if normalized.startswith(prefix):
                normalized = normalized[len(prefix):].strip()
                changed = True
                break
    return normalized


def is_generic_browser_reference(key: str) -> bool:
    """Return True when the phrase refers to the browser generically."""
    return normalize_generic_app_key(key) == "browser"

_DISCOVERY_CACHE: dict[bool, dict[str, Any]] = {
    False: {"timestamp": 0.0, "apps": []},
    True: {"timestamp": 0.0, "apps": []},
}
_UWP_CACHE: dict[str, Any] = {"timestamp": 0.0, "apps": []}
_DISCOVERY_TTL_SECONDS = 60.0

KNOWN_WINDOWS_PATHS: dict[str, list[str]] = {
    "chrome.exe": [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ],
    "msedge.exe": [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ],
    "firefox.exe": [
        r"C:\Program Files\Mozilla Firefox\firefox.exe",
        r"C:\Program Files (x86)\Mozilla Firefox\firefox.exe",
    ],
    "Code.exe": [
        r"%LOCALAPPDATA%\Programs\Microsoft VS Code\Code.exe",
        r"C:\Program Files\Microsoft VS Code\Code.exe",
    ],
    "vlc.exe": [
        r"C:\Program Files\VideoLAN\VLC\vlc.exe",
        r"C:\Program Files (x86)\VideoLAN\VLC\vlc.exe",
    ],
}


def _read_default_browser_prog_id() -> Optional[str]:
    """Read the per-user default browser ProgId from the URL associations."""
    if winreg is None:
        return None
    for scheme in ("http", "https"):
        subkey = rf"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\{scheme}\UserChoice"
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey) as key:
                value, _ = winreg.QueryValueEx(key, "ProgId")
        except OSError:
            continue
        prog_id = str(value).strip()
        if prog_id:
            return prog_id
    return None


def _read_prog_id_open_command(prog_id: Optional[str]) -> Optional[str]:
    """Resolve a ProgId to its shell open command string."""
    if winreg is None or not prog_id:
        return None
    subkey = rf"{prog_id}\shell\open\command"
    attempts = (
        (winreg.HKEY_CLASSES_ROOT, subkey),
        (winreg.HKEY_CURRENT_USER, rf"Software\Classes\{subkey}"),
        (winreg.HKEY_LOCAL_MACHINE, rf"Software\Classes\{subkey}"),
    )
    for hive, path in attempts:
        try:
            with winreg.OpenKey(hive, path) as key:
                value, _ = winreg.QueryValueEx(key, "")
        except OSError:
            continue
        command = str(value).strip()
        if command:
            return command
    return None


def _extract_executable(command: Optional[str]) -> Optional[str]:
    """Extract the executable path from a shell command string."""
    if not command:
        return None
    candidate = ""
    quoted = re.match(r'^\s*"([^"]+)"', command)
    if quoted:
        candidate = quoted.group(1)
    else:
        unquoted = re.match(r"^\s*(.+?\.exe)\b", command, re.IGNORECASE)
        if unquoted:
            candidate = unquoted.group(1)
        else:
            parts = command.split()
            candidate = parts[0] if parts else ""
    expanded = os.path.expandvars(candidate).strip()
    return expanded or None


def _fallback_browser_executable() -> Optional[str]:
    """Best-effort browser executable lookup when the registry is unhelpful."""
    try:
        webbrowser.get()
    except webbrowser.Error:
        pass
    for candidate in ("msedge.exe", "chrome.exe", "firefox.exe"):
        hit = shutil.which(candidate)
        if hit:
            return hit
        for raw_path in KNOWN_WINDOWS_PATHS.get(candidate, []):
            expanded = Path(os.path.expandvars(raw_path))
            if expanded.is_file():
                return str(expanded)
    return None


def resolve_default_browser() -> dict[str, Any]:
    """Resolve the system default web browser to a launch descriptor."""
    exe = _extract_executable(_read_prog_id_open_command(_read_default_browser_prog_id()))
    if not exe or not Path(exe).is_file():
        exe = _fallback_browser_executable()
    if not exe:
        raise FileNotFoundError("Could not determine the default web browser.")
    return {
        "display_name": "Default Browser",
        "application_type": "win32",
        "launch_identifier": exe,
        "is_shortcut": False,
        "discovery_source": "default_browser",
        "launch_method": "executable",
    }


def _get_window_titles_by_pid() -> dict[int, str]:
    titles: dict[int, str] = {}
    try:
        import win32gui
        import win32process
    except ImportError:
        return titles

    def _callback(hwnd: int, _: Any) -> bool:
        if not win32gui.IsWindowVisible(hwnd):
            return True
        title = win32gui.GetWindowText(hwnd)
        if title and title.strip():
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if pid and pid not in titles:
                titles[pid] = title.strip()
        return True

    try:
        win32gui.EnumWindows(_callback, None)
    except Exception:
        pass
    return titles


def list_running_apps(include_background: bool = False) -> list[dict[str, Any]]:
    """List running Windows applications/processes with optional window titles."""
    titles_by_pid = _get_window_titles_by_pid()
    apps: list[dict[str, Any]] = []

    for proc in psutil.process_iter(["pid", "name", "exe", "memory_info", "status"]):
        try:
            info = proc.info
            pid = int(info["pid"])
            name = info.get("name") or ""
            if not name:
                continue
            title = titles_by_pid.get(pid, "")
            if not include_background and not title and name.lower() in PROTECTED_SYSTEM_PROCESSES:
                continue
            mem_info = info.get("memory_info")
            mem_mb = round(mem_info.rss / (1024 * 1024), 1) if mem_info else 0.0
            apps.append(
                {
                    "pid": pid,
                    "name": name,
                    "exe": info.get("exe") or "",
                    "status": info.get("status") or "",
                    "memory_mb": mem_mb,
                    "window_title": title,
                    "has_window": bool(title),
                }
            )
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue

    apps.sort(key=lambda item: (not item["has_window"], -item["memory_mb"], item["name"].lower()))
    return apps


def _validate_app_query(app_name: str) -> str:
    cleaned = app_name.strip()
    if not cleaned:
        raise ValueError("app_name must not be empty.")
    if _UNSAFE_CHARS_RE.search(cleaned):
        raise ValueError("app_name contains disallowed shell characters.")
    if "/" in cleaned or "\\" in cleaned:
        raise ValueError("app_name must be an application name, not a raw path.")
    return cleaned


def validate_application_alias(alias: str) -> str:
    return _validate_app_query(alias)


def validate_application_registration(application_type: str, launch_identifier: str) -> tuple[str, str]:
    target = launch_identifier.strip()
    if not target or _UNSAFE_CHARS_RE.search(target):
        raise ValueError("Launch identifier must be a non-empty local executable, shortcut, or Store App ID.")
    if application_type == "uwp":
        if not re.fullmatch(r"[A-Za-z0-9._-]+![A-Za-z0-9._-]+", target):
            raise ValueError("Store applications must use a valid package App ID containing '!'.")
        return "uwp", "uwp_appsfolder"
    if application_type not in {"win32", "shortcut"}:
        raise ValueError("application_type must be 'win32', 'shortcut', or 'uwp'.")
    path = Path(os.path.expandvars(target))
    if not path.is_file() or path.suffix.casefold() not in {".exe", ".com", ".lnk"}:
        raise ValueError("Registered launch target must be an existing .exe, .com, or .lnk file.")
    if path.suffix.casefold() == ".lnk":
        return "shortcut", "startfile"
    return "win32", "executable"


def _find_start_menu_shortcuts() -> list[dict[str, Any]]:
    roots = [
        Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
    ]
    found: list[dict[str, Any]] = []
    for root in roots:
        if not root.exists():
            continue
        for dirpath, _, filenames in os.walk(root):
            for fname in filenames:
                if fname.lower().endswith(".lnk"):
                    display = fname[:-4].strip()
                    if display:
                        found.append(
                            {
                                "display_name": display,
                                "aliases": [display.lower()],
                                "application_type": "shortcut",
                                "launch_identifier": str(Path(dirpath) / fname),
                                "discovery_source": "start_menu",
                                "launch_method": "startfile",
                            }
                        )
    return found


def _find_start_menu_shortcut(query_lower: str) -> Optional[Path]:
    shortcuts = _find_start_menu_shortcuts()
    for entry in shortcuts:
        if query_lower == entry["display_name"].lower():
            return Path(entry["launch_identifier"])
    for entry in shortcuts:
        if query_lower in entry["display_name"].lower():
            return Path(entry["launch_identifier"])
    return None


def _discover_registry_app_paths() -> list[dict[str, Any]]:
    apps: list[dict[str, Any]] = []
    try:
        import winreg
    except ImportError:
        return apps

    subkey_path = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, subkey_path) as key:
                count = winreg.QueryInfoKey(key)[0]
                for i in range(count):
                    try:
                        subname = winreg.EnumKey(key, i)
                        with winreg.OpenKey(key, subname) as subkey:
                            val, _ = winreg.QueryValueEx(subkey, "")
                            exe_path = str(val).strip().strip('"')
                            if exe_path and Path(os.path.expandvars(exe_path)).exists():
                                stem = Path(subname).stem
                                apps.append(
                                    {
                                        "display_name": stem,
                                        "aliases": [stem.lower(), subname.lower()],
                                        "application_type": "win32",
                                        "launch_identifier": os.path.expandvars(exe_path),
                                        "discovery_source": "registry_app_paths",
                                        "launch_method": "executable",
                                    }
                                )
                    except OSError:
                        continue
        except OSError:
            continue
    return apps


def _discover_registry_uninstall_entries() -> list[dict[str, Any]]:
    apps: list[dict[str, Any]] = []
    try:
        import winreg
    except ImportError:
        return apps

    subkeys = (
        r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
        r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
    )
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for subkey_path in subkeys:
            try:
                with winreg.OpenKey(hive, subkey_path) as root:
                    count = winreg.QueryInfoKey(root)[0]
                    for index in range(count):
                        try:
                            subname = winreg.EnumKey(root, index)
                            with winreg.OpenKey(root, subname) as entry:
                                display_name = str(winreg.QueryValueEx(entry, "DisplayName")[0]).strip()
                                display_icon = str(winreg.QueryValueEx(entry, "DisplayIcon")[0]).strip()
                        except OSError:
                            continue
                        match = re.search(r'"([^"]+\.exe)"|([^,\r\n]+?\.exe)(?:,\s*-?\d+)?$', display_icon, re.IGNORECASE)
                        if not display_name or not match:
                            continue
                        executable = (match.group(1) or match.group(2) or "").strip().strip('"')
                        executable = os.path.expandvars(executable)
                        if not executable or not Path(executable).is_file():
                            continue
                        apps.append(
                            {
                                "display_name": display_name,
                                "aliases": [display_name.casefold()],
                                "application_type": "win32",
                                "launch_identifier": executable,
                                "discovery_source": "registry_uninstall",
                                "launch_method": "executable",
                            }
                        )
            except OSError:
                continue
    return apps


def _discover_path_executables() -> list[dict[str, Any]]:
    apps: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw_directory in os.environ.get("PATH", "").split(os.pathsep):
        directory = Path(raw_directory.strip('"'))
        if not directory.is_dir():
            continue
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    if not entry.is_file() or Path(entry.name).suffix.casefold() not in {".exe", ".com"}:
                        continue
                    executable = str(Path(entry.path))
                    normalized = os.path.normcase(os.path.abspath(executable))
                    if normalized in seen:
                        continue
                    seen.add(normalized)
                    stem = Path(entry.name).stem.strip()
                    if not stem:
                        continue
                    apps.append(
                        {
                            "display_name": stem,
                            "aliases": [stem.casefold(), entry.name.casefold()],
                            "application_type": "win32",
                            "launch_identifier": executable,
                            "discovery_source": "path",
                            "launch_method": "executable",
                        }
                    )
        except OSError:
            continue
    return apps


def _discover_uwp_start_apps(refresh: bool = False) -> list[dict[str, Any]]:
    """Discover installed Windows Store / UWP & Start apps via PowerShell Get-StartApps."""
    now = time.time()
    if not refresh and _UWP_CACHE["apps"] and (now - _UWP_CACHE["timestamp"] < _DISCOVERY_TTL_SECONDS):
        return list(_UWP_CACHE["apps"])
    try:
        completed = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress",
            ],
            shell=False,
            capture_output=True,
            text=True,
            timeout=6,
        )
        if completed.returncode != 0 or not completed.stdout.strip():
            return []
        raw = json.loads(completed.stdout)
        items = raw if isinstance(raw, list) else [raw]
        apps: list[dict[str, Any]] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            name = str(item.get("Name") or "").strip()
            app_id = str(item.get("AppID") or "").strip()
            if not name or not app_id:
                continue
            if "!" in app_id:
                app_type = "uwp"
            elif "\\" in app_id:
                app_type = "win32"
            else:
                continue
            apps.append(
                {
                    "display_name": name,
                    "aliases": [name.lower()],
                    "application_type": app_type,
                    "launch_identifier": app_id,
                    "discovery_source": "uwp_start_apps",
                    "launch_method": "uwp_appsfolder" if app_type == "uwp" else "startfile",
                }
            )
        _UWP_CACHE["apps"] = apps
        _UWP_CACHE["timestamp"] = now
        return list(apps)
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
        return []


def discover_installed_applications(
    include_uwp: bool = True,
    refresh: bool = False,
) -> list[dict[str, Any]]:
    """Discover installed Windows applications (Win32, Registry, Start Menu, UWP/Store)."""
    now = time.time()
    cache = _DISCOVERY_CACHE[include_uwp]
    if not refresh and cache["apps"] and (now - cache["timestamp"] < _DISCOVERY_TTL_SECONDS):
        return list(cache["apps"])

    merged: dict[str, dict[str, Any]] = {}

    def _add(entry: dict[str, Any]) -> None:
        display = str(entry.get("display_name") or "").strip()
        if not display:
            return
        k = display.lower()
        if k not in merged:
            merged[k] = {
                "display_name": display,
                "aliases": sorted(set(str(a).lower() for a in entry.get("aliases", []) if a)),
                "application_type": entry.get("application_type", "win32"),
                "launch_identifier": entry.get("launch_identifier", ""),
                "discovery_source": entry.get("discovery_source", "unknown"),
                "launch_method": entry.get("launch_method", "executable"),
            }
        else:
            existing_aliases = set(merged[k]["aliases"])
            existing_aliases.update(str(a).lower() for a in entry.get("aliases", []) if a)
            merged[k]["aliases"] = sorted(existing_aliases)
            existing_sources = set(str(merged[k]["discovery_source"]).split(","))
            existing_sources.add(str(entry.get("discovery_source", "unknown")))
            merged[k]["discovery_source"] = ",".join(sorted(existing_sources))

    # 1. Known aliases resolved on this machine
    for alias, candidates in KNOWN_APP_ALIASES.items():
        for cand in candidates:
            hit = shutil.which(cand)
            if not hit:
                for raw_path in KNOWN_WINDOWS_PATHS.get(cand, []):
                    expanded = Path(os.path.expandvars(raw_path))
                    if expanded.exists():
                        hit = str(expanded)
                        break
            if hit:
                _add(
                    {
                        "display_name": alias.title(),
                        "aliases": [alias, cand.lower(), Path(hit).stem.lower()],
                        "application_type": "win32",
                        "launch_identifier": hit,
                        "discovery_source": "path",
                        "launch_method": "executable",
                    }
                )
                break

    # 2. Registry App Paths
    for entry in _discover_registry_app_paths():
        _add(entry)

    # 3. Registry uninstall entries and Start Menu shortcuts
    for entry in _discover_registry_uninstall_entries():
        _add(entry)
    for entry in _find_start_menu_shortcuts():
        _add(entry)

    # 4. Executables available on PATH
    for entry in _discover_path_executables():
        _add(entry)

    # 5. Microsoft Store / UWP & StartApps
    if include_uwp:
        for entry in _discover_uwp_start_apps(refresh=refresh):
            _add(entry)

    result = sorted(merged.values(), key=lambda x: x["display_name"].lower())
    cache["apps"] = result
    cache["timestamp"] = now
    return list(result)


def resolve_application(
    app_name: str,
    extra_aliases: Optional[dict[str, list[str]]] = None,
    registered_app: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Resolve an application name to a structured target descriptor."""
    cleaned = _validate_app_query(app_name)
    key = cleaned.lower()

    if is_generic_browser_reference(key):
        return resolve_default_browser()

    if registered_app:
        target = str(registered_app.get("executable") or "").strip()
        app_type = str(registered_app.get("application_type") or "win32")
        if not target:
            raise FileNotFoundError(f"Registered application '{app_name}' has no launch target.")
        is_shortcut = target.lower().endswith(".lnk")
        if app_type != "uwp" and not Path(os.path.expandvars(target)).is_file():
            raise FileNotFoundError(f"Registered application '{app_name}' is unavailable: {target}")
        return {
            "display_name": str(registered_app.get("name") or cleaned),
            "application_type": app_type,
            "launch_identifier": os.path.expandvars(target),
            "is_shortcut": is_shortcut,
            "discovery_source": str(registered_app.get("discovery_source") or "custom"),
            "launch_method": str(registered_app.get("launch_method") or "executable"),
        }

    candidates: list[str] = []
    if extra_aliases and key in extra_aliases:
        candidates.extend(extra_aliases[key])
    candidates.extend(KNOWN_APP_ALIASES.get(key, []))
    if not candidates:
        candidates.append(cleaned if key.endswith(".exe") else f"{cleaned}.exe")
        candidates.append(cleaned)

    for candidate in candidates:
        cand_path = Path(os.path.expandvars(candidate))
        if cand_path.is_absolute() and cand_path.exists():
            return {
                "display_name": cleaned,
                "application_type": "shortcut" if cand_path.suffix.lower() == ".lnk" else "win32",
                "launch_identifier": str(cand_path),
                "is_shortcut": cand_path.suffix.lower() == ".lnk",
                "discovery_source": "path",
                "launch_method": "startfile" if cand_path.suffix.lower() == ".lnk" else "executable",
            }
        if "!" in candidate and "\\" not in candidate:
            return {
                "display_name": cleaned,
                "application_type": "uwp",
                "launch_identifier": candidate,
                "is_shortcut": False,
                "discovery_source": "uwp_start_apps",
                "launch_method": "uwp_appsfolder",
            }
        which_hit = shutil.which(candidate)
        if which_hit:
            return {
                "display_name": cleaned,
                "application_type": "win32",
                "launch_identifier": which_hit,
                "is_shortcut": False,
                "discovery_source": "path",
                "launch_method": "executable",
            }

        for raw_path in KNOWN_WINDOWS_PATHS.get(candidate, []):
            expanded = Path(os.path.expandvars(raw_path))
            if expanded.exists():
                return {
                    "display_name": cleaned,
                    "application_type": "win32",
                    "launch_identifier": str(expanded),
                    "is_shortcut": False,
                    "discovery_source": "path",
                    "launch_method": "executable",
                }

    # Check Registry App Paths
    reg_apps = _discover_registry_app_paths()
    for entry in reg_apps:
        if key == entry["display_name"].lower() or key in entry["aliases"]:
            return {
                "display_name": entry["display_name"],
                "application_type": "win32",
                "launch_identifier": entry["launch_identifier"],
                "is_shortcut": False,
                "discovery_source": entry.get("discovery_source", "registry_app_paths"),
                "launch_method": entry.get("launch_method", "executable"),
            }

    # Check Start Menu shortcuts
    shortcut = _find_start_menu_shortcut(key)
    if shortcut is not None:
        return {
            "display_name": shortcut.stem,
            "application_type": "shortcut",
            "launch_identifier": str(shortcut),
            "is_shortcut": True,
            "discovery_source": "start_menu",
            "launch_method": "startfile",
        }

    # Check UWP / Store StartApps by exact display name to avoid ambiguous substring matches.
    uwp_apps = _discover_uwp_start_apps()
    for entry in uwp_apps:
        if key == entry["display_name"].casefold():
            return {
                "display_name": entry["display_name"],
                "application_type": entry["application_type"],
                "launch_identifier": entry["launch_identifier"],
                "is_shortcut": False,
                "discovery_source": entry.get("discovery_source", "uwp_start_apps"),
                "launch_method": entry.get("launch_method", "uwp_appsfolder"),
            }

    discovered = discover_installed_applications(include_uwp=True, refresh=False)
    exact_matches = [
        entry
        for entry in discovered
        if key == str(entry.get("display_name", "")).casefold()
        or key in {str(alias).casefold() for alias in entry.get("aliases", [])}
    ]
    if len(exact_matches) == 1:
        entry = exact_matches[0]
        is_shortcut = str(entry.get("launch_identifier", "")).lower().endswith(".lnk")
        return {
            "display_name": entry["display_name"],
            "application_type": entry.get("application_type", "win32"),
            "launch_identifier": entry["launch_identifier"],
            "is_shortcut": is_shortcut,
            "discovery_source": entry.get("discovery_source", "unknown"),
            "launch_method": entry.get("launch_method", "executable"),
        }
    if len(exact_matches) > 1:
        names = ", ".join(sorted(str(entry["display_name"]) for entry in exact_matches))
        raise ValueError(f"Application name '{app_name}' is ambiguous: {names}.")

    raise FileNotFoundError(f"Application '{app_name}' is not installed or could not be found.")


def _resolve_application_target(app_name: str) -> tuple[str, bool]:
    """Resolve an app name to a safe executable path or Start Menu shortcut.

    Returns (target, is_shortcut).
    """
    resolved = resolve_application(app_name)
    return resolved["launch_identifier"], bool(resolved["is_shortcut"])


def _snapshot_processes_and_windows() -> tuple[set[int], dict[int, str]]:
    pids: set[int] = set()
    for proc in psutil.process_iter(["pid"]):
        try:
            pids.add(int(proc.info["pid"]))
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    return pids, _get_window_titles_by_pid()


def _verify_launch(
    app_name: str,
    display_name: str,
    launch_identifier: str,
    app_type: str,
    baseline_pids: set[int],
    baseline_windows: dict[int, str],
    spawned_proc: Optional[subprocess.Popen[Any]] = None,
    timeout_seconds: float = 2.5,
) -> dict[str, Any]:
    """Verify whether the launched application produced a running process or window."""
    key = app_name.lower()
    display_key = display_name.lower()
    expected_names: set[str] = {key, f"{key}.exe", display_key, f"{display_key}.exe"}
    for cand in KNOWN_APP_ALIASES.get(key, []):
        expected_names.add(cand.lower())
    if app_type == "win32" and launch_identifier:
        expected_names.add(Path(launch_identifier).name.lower())

    deadline = time.monotonic() + max(0.0, timeout_seconds)
    while True:
        if spawned_proc is not None and app_type != "uwp":
            rc = spawned_proc.poll()
            if rc is not None and rc != 0:
                raise RuntimeError(f"Application '{app_name}' exited immediately with code {rc}.")

        current_windows = _get_window_titles_by_pid()
        for pid, title in current_windows.items():
            if pid not in baseline_windows or baseline_windows.get(pid) != title:
                if key in title.lower() or display_key in title.lower() or pid not in baseline_pids:
                    try:
                        process_name = psutil.Process(pid).name()
                    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                        process_name = ""
                    return {
                        "verified": True,
                        "verification_detail": "new_window",
                        "pid": pid,
                        "process_name": process_name,
                        "window_title": title,
                    }

        for proc in psutil.process_iter(["pid", "name"]):
            try:
                pid = int(proc.info["pid"])
                pname = (proc.info.get("name") or "").lower()
                if app_type == "uwp" and spawned_proc is not None and pid == spawned_proc.pid:
                    continue
                if pid not in baseline_pids and (
                    pname in expected_names
                    or key in pname
                    or display_key in pname
                    or (app_type != "uwp" and spawned_proc is not None and pid == spawned_proc.pid)
                ):
                    return {
                        "verified": True,
                        "verification_detail": "new_process",
                        "pid": pid,
                        "process_name": proc.info.get("name") or "",
                        "window_title": current_windows.get(pid, ""),
                    }
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue

        if time.monotonic() >= deadline:
            break
        time.sleep(0.25)

    # Check if an already-running single-instance process exists
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            pname = (proc.info.get("name") or "").lower()
            if pname in expected_names:
                pid = int(proc.info["pid"])
                return {
                    "verified": True,
                    "verification_detail": "already_running",
                    "pid": pid,
                    "process_name": proc.info.get("name") or "",
                    "window_title": _get_window_titles_by_pid().get(pid, ""),
                }
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue

    return {
        "verified": False,
        "verification_detail": "unconfirmed_after_timeout",
        "pid": spawned_proc.pid if spawned_proc is not None else None,
        "window_title": "",
    }


def open_application(
    app_name: str,
    args: Optional[list[str]] = None,
    verify_timeout: Optional[float] = None,
    extra_aliases: Optional[dict[str, list[str]]] = None,
    registered_app: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Safely launch a Windows application without shell injection and verify launch."""
    resolved = resolve_application(
        app_name,
        extra_aliases=extra_aliases,
        registered_app=registered_app,
    )
    target = resolved["launch_identifier"]
    app_type = resolved["application_type"]
    is_shortcut = bool(resolved["is_shortcut"])
    display_name = resolved["display_name"]
    effective_timeout = verify_timeout if verify_timeout is not None else (5.0 if app_type == "uwp" else 2.5)

    clean_args: list[str] = []
    if args:
        for arg in args:
            arg_str = str(arg)
            if _UNSAFE_CHARS_RE.search(arg_str):
                raise ValueError("Application argument contains disallowed characters.")
            clean_args.append(arg_str)

    baseline_pids, baseline_windows = _snapshot_processes_and_windows()
    spawned_proc: Optional[subprocess.Popen[Any]] = None
    method = "popen"

    if app_type == "uwp":
        method = "uwp_appsfolder"
        spawned_proc = subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{target}"], shell=False)
    elif (is_shortcut or not clean_args) and hasattr(os, "startfile"):
        method = "startfile"
        os.startfile(target)  # noqa: S606 - resolved against allowlist/Start Menu/Registry
    else:
        spawned_proc = subprocess.Popen([target, *clean_args], shell=False)

    verify_info = _verify_launch(
        app_name=app_name,
        display_name=display_name,
        launch_identifier=target,
        app_type=app_type,
        baseline_pids=baseline_pids,
        baseline_windows=baseline_windows,
        spawned_proc=spawned_proc,
        timeout_seconds=effective_timeout,
    )

    result = {
        "ok": bool(verify_info["verified"]),
        "app_name": app_name,
        "display_name": display_name,
        "application_type": app_type,
        "launch_identifier": target,
        "target": target,
        "method": method,
        **verify_info,
    }
    if not result["verified"]:
        result["error"] = f"Launch was not verified ({result['verification_detail']})."
    return result


def _resolve_running_process(
    app_name: str,
    target_identifier: Optional[str] = None,
    pid: Optional[int] = None,
    expected_process_name: Optional[str] = None,
) -> tuple[str, int]:
    cleaned = _validate_app_query(app_name)
    key = cleaned.casefold()
    candidate_names = {candidate.casefold() for candidate in KNOWN_APP_ALIASES.get(key, [])}
    candidate_names.add(key if key.endswith(".exe") else f"{key}.exe")
    candidate_names.add(key)
    if is_generic_browser_reference(key):
        try:
            browser = resolve_default_browser()
            candidate_names.add(Path(str(browser["launch_identifier"])).name.casefold())
        except (FileNotFoundError, OSError):
            pass
    if expected_process_name:
        expected_name = Path(expected_process_name).name.strip()
        if not _SAFE_PROC_NAME_RE.match(expected_name):
            raise ValueError(f"Unsafe stored process name: {expected_process_name}")
        candidate_names.add(expected_name.casefold())

    target_path = ""
    if target_identifier and "!" not in target_identifier:
        target_path = os.path.normcase(os.path.abspath(os.path.expandvars(target_identifier)))
        candidate_names.add(Path(target_identifier).name.casefold())

    protected_matches = candidate_names.intersection(PROTECTED_SYSTEM_PROCESSES)
    if protected_matches:
        raise ValueError(f"Refusing to close protected system process: {sorted(protected_matches)[0]}")

    matches: list[tuple[int, str]] = []
    for proc in psutil.process_iter(["pid", "name", "exe"]):
        try:
            process_name = str(proc.info.get("name") or "").strip()
            if not process_name:
                continue
            process_pid = int(proc.info["pid"])
            process_name_key = process_name.casefold()
            executable = proc.info.get("exe")
            path_match = bool(
                target_path
                and executable
                and os.path.normcase(os.path.abspath(str(executable))) == target_path
            )
            name_match = process_name_key in candidate_names and (
                not target_path or not executable or process_name_key == (expected_process_name or "").casefold()
            )
            if not name_match and not path_match:
                continue
            if process_name_key in PROTECTED_SYSTEM_PROCESSES:
                raise ValueError(f"Refusing to close protected system process: {process_name}")
            if not _SAFE_PROC_NAME_RE.match(process_name):
                raise ValueError(f"Unsafe process name: {process_name}")
            if pid is None or pid == process_pid:
                matches.append((process_pid, process_name))
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue

    if not matches:
        raise FileNotFoundError(f"No running application found matching: {app_name}")
    if pid is not None and not any(found_pid == pid for found_pid, _ in matches):
        raise FileNotFoundError(f"Process {pid} is not a running instance of {app_name}.")
    if len(matches) > 1:
        visible_pids = set(_get_window_titles_by_pid()).intersection(found_pid for found_pid, _ in matches)
        if len(visible_pids) == 1:
            selected_pid = next(iter(visible_pids))
            return next((name, selected_pid) for found_pid, name in matches if found_pid == selected_pid)
        pids = sorted(found_pid for found_pid, _ in matches)
        raise ValueError(f"Multiple running instances of '{app_name}' were found; specify one of these PIDs: {pids}.")
    process_pid, process_name = matches[0]
    return process_name, process_pid


def _request_window_close(pid: int) -> bool:
    try:
        import win32con
        import win32gui
        import win32process
    except ImportError:
        return False

    deadline = time.monotonic() + 2.0
    while True:
        posted = False

        def _callback(hwnd: int, _: Any) -> bool:
            nonlocal posted
            if not win32gui.IsWindowVisible(hwnd):
                return True
            _, window_pid = win32process.GetWindowThreadProcessId(hwnd)
            if window_pid == pid:
                win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
                posted = True
            return True

        win32gui.EnumWindows(_callback, None)
        if posted:
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.1)


def _wait_for_process_exit(pid: int, timeout_seconds: float) -> bool:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if not psutil.pid_exists(pid):
            return True
        time.sleep(0.1)
    return not psutil.pid_exists(pid)


def close_application(
    app_name: str,
    force: bool = False,
    pid: Optional[int] = None,
    target_identifier: Optional[str] = None,
    expected_process_name: Optional[str] = None,
    confirmed: bool = False,
) -> dict[str, Any]:
    """Request a graceful window close; force termination is an explicit opt-in."""
    if force and not confirmed:
        raise PermissionError("Force termination requires explicit confirmation.")
    process_name, target_pid = _resolve_running_process(
        app_name,
        target_identifier=target_identifier,
        pid=pid,
        expected_process_name=expected_process_name,
    )
    close_requested = _request_window_close(target_pid)
    if close_requested and _wait_for_process_exit(target_pid, timeout_seconds=2.5):
        return {
            "ok": True,
            "app_name": app_name,
            "process_name": process_name,
            "pid": target_pid,
            "operation": "graceful_close",
            "method": "wm_close",
            "forced": False,
            "verified": True,
            "verification_status": "process_exited",
        }

    if not close_requested:
        graceful = subprocess.run(
            ["taskkill", "/PID", str(target_pid)],
            shell=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if _wait_for_process_exit(target_pid, timeout_seconds=2.5):
            return {
                "ok": True,
                "app_name": app_name,
                "process_name": process_name,
                "pid": target_pid,
                "operation": "graceful_close",
                "method": "taskkill",
                "forced": False,
                "verified": True,
                "verification_status": "process_exited",
            }

    if not force:
        return {
            "ok": False,
            "app_name": app_name,
            "process_name": process_name,
            "pid": target_pid,
            "operation": "graceful_close",
            "forced": False,
            "verified": False,
            "verification_status": "process_still_running",
            "requires_confirmation": True,
            "error": (
                "The application is still running. Confirm explicitly before requesting force termination."
                if close_requested
                else (graceful.stderr or graceful.stdout or "Graceful close did not exit the process.").strip()
            ),
        }

    completed = subprocess.run(
        ["taskkill", "/PID", str(target_pid), "/F"],
        shell=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    exited = _wait_for_process_exit(target_pid, timeout_seconds=2.5)
    if completed.returncode != 0 or not exited:
        error = (completed.stderr or completed.stdout or "Force termination could not be verified.").strip()
        return {
            "ok": False,
            "app_name": app_name,
            "process_name": process_name,
            "pid": target_pid,
            "operation": "force_terminate",
            "forced": True,
            "verified": False,
            "verification_status": "process_still_running",
            "error": error,
        }
    return {
        "ok": True,
        "app_name": app_name,
        "process_name": process_name,
        "pid": target_pid,
        "closed_pids": [target_pid],
        "operation": "force_terminate",
        "forced": True,
        "verified": True,
        "verification_status": "process_exited",
    }
