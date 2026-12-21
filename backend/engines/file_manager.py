"""Offline-first Windows file management engine for VORA."""

from __future__ import annotations

import os
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

DEFAULT_EXCLUDE_DIRS: frozenset[str] = frozenset(
    {".git", "node_modules", "__pycache__", ".venv", "venv", "$RECYCLE.BIN", "System Volume Information"}
)

EXTENSION_CATEGORIES: dict[str, str] = {
    # Documents
    ".pdf": "Documents",
    ".doc": "Documents",
    ".docx": "Documents",
    ".txt": "Documents",
    ".md": "Documents",
    ".rtf": "Documents",
    ".odt": "Documents",
    ".xls": "Documents",
    ".xlsx": "Documents",
    ".csv": "Documents",
    ".ppt": "Documents",
    ".pptx": "Documents",
    # Images
    ".png": "Images",
    ".jpg": "Images",
    ".jpeg": "Images",
    ".gif": "Images",
    ".bmp": "Images",
    ".webp": "Images",
    ".svg": "Images",
    ".ico": "Images",
    # Audio
    ".mp3": "Audio",
    ".wav": "Audio",
    ".flac": "Audio",
    ".aac": "Audio",
    ".ogg": "Audio",
    ".m4a": "Audio",
    # Video
    ".mp4": "Video",
    ".mkv": "Video",
    ".avi": "Video",
    ".mov": "Video",
    ".wmv": "Video",
    ".webm": "Video",
    # Archives
    ".zip": "Archives",
    ".rar": "Archives",
    ".7z": "Archives",
    ".tar": "Archives",
    ".gz": "Archives",
    # Code
    ".py": "Code",
    ".js": "Code",
    ".ts": "Code",
    ".tsx": "Code",
    ".jsx": "Code",
    ".json": "Code",
    ".html": "Code",
    ".css": "Code",
    ".yaml": "Code",
    ".yml": "Code",
    ".xml": "Code",
    ".sql": "Code",
    # Installers / Scripts
    ".exe": "Installers",
    ".msi": "Installers",
}


def _resolve_path(path: str | Path) -> Path:
    if not path or not str(path).strip():
        raise ValueError("Path must not be empty.")
    return Path(path).expanduser().resolve()


def _format_timestamp(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


def _entry_metadata(path: Path, stat_result: Optional[os.stat_result] = None) -> dict[str, Any]:
    st = stat_result or path.stat()
    is_dir = path.is_dir()
    return {
        "name": path.name,
        "path": str(path),
        "parent": str(path.parent),
        "is_dir": is_dir,
        "is_file": not is_dir,
        "extension": "" if is_dir else path.suffix.lower(),
        "size_bytes": 0 if is_dir else st.st_size,
        "created_at": _format_timestamp(st.st_ctime),
        "modified_at": _format_timestamp(st.st_mtime),
    }


def get_metadata(path: str) -> dict[str, Any]:
    """Return file or directory metadata for an existing path."""
    resolved = _resolve_path(path)
    if not resolved.exists():
        raise FileNotFoundError(f"Path not found: {resolved}")
    return _entry_metadata(resolved)


def search_files(
    directory: str = ".",
    query: str = "",
    extension: Optional[str] = None,
    max_results: int = 100,
    recursive: bool = True,
    include_dirs: bool = False,
    exclude_dirs: Optional[Iterable[str]] = None,
) -> list[dict[str, Any]]:
    """Search for files (and optionally directories) using os.scandir/os.walk."""
    if max_results <= 0:
        raise ValueError("max_results must be positive.")

    root = _resolve_path(directory) if directory else Path.cwd().resolve()
    if not root.exists() or not root.is_dir():
        raise FileNotFoundError(f"Search directory not found: {root}")

    query_lower = query.strip().lower()
    norm_ext: Optional[str] = None
    if extension and extension.strip():
        norm_ext = extension.strip().lower()
        if not norm_ext.startswith("."):
            norm_ext = f".{norm_ext}"

    excluded = set(DEFAULT_EXCLUDE_DIRS) if exclude_dirs is None else set(exclude_dirs)
    results: list[dict[str, Any]] = []
    truncated = False

    def _matches(name: str, is_dir: bool) -> bool:
        if is_dir and not include_dirs:
            return False
        if norm_ext is not None:
            if is_dir or Path(name).suffix.lower() != norm_ext:
                return False
        if query_lower and query_lower not in name.lower():
            return False
        return True

    if recursive:
        for dirpath, dirnames, filenames in os.walk(root, topdown=True):
            dirnames[:] = [d for d in dirnames if d not in excluded]
            current_dir = Path(dirpath)
            if include_dirs:
                for dname in dirnames:
                    if _matches(dname, True):
                        p = current_dir / dname
                        try:
                            results.append(_entry_metadata(p))
                        except OSError:
                            continue
                        if len(results) >= max_results:
                            truncated = True
                            break
            if truncated:
                break
            for fname in filenames:
                if _matches(fname, False):
                    p = current_dir / fname
                    try:
                        results.append(_entry_metadata(p))
                    except OSError:
                        continue
                    if len(results) >= max_results:
                        truncated = True
                        break
            if truncated:
                break
    else:
        with os.scandir(root) as it:
            for entry in it:
                try:
                    is_dir = entry.is_dir(follow_symlinks=False)
                except OSError:
                    continue
                if is_dir and entry.name in excluded:
                    continue
                if _matches(entry.name, is_dir):
                    try:
                        results.append(_entry_metadata(Path(entry.path), entry.stat(follow_symlinks=False)))
                    except OSError:
                        continue
                    if len(results) >= max_results:
                        break

    return results


def open_file(path: str) -> dict[str, Any]:
    """Open a local file or folder with the default Windows application."""
    resolved = _resolve_path(path)
    if not resolved.exists():
        raise FileNotFoundError(f"Path not found: {resolved}")
    if hasattr(os, "startfile"):
        os.startfile(str(resolved))  # noqa: S606 - local path validated to exist
    else:
        raise OSError("os.startfile is only available on Windows.")
    return {"ok": True, "path": str(resolved), "action": "open_file"}


def create_directory(path: str, exist_ok: bool = True) -> dict[str, Any]:
    """Create a directory (including parent directories if needed)."""
    resolved = _resolve_path(path)
    resolved.mkdir(parents=True, exist_ok=exist_ok)
    return {"ok": True, "path": str(resolved), "created": True}


def rename_file(path: str, new_name: str, overwrite: bool = False) -> dict[str, Any]:
    """Rename a file or directory within its parent folder."""
    src = _resolve_path(path)
    if not src.exists():
        raise FileNotFoundError(f"Source path not found: {src}")

    clean_name = new_name.strip()
    if not clean_name or any(sep in clean_name for sep in ("/", "\\")) or clean_name in {".", ".."}:
        raise ValueError("new_name must be a valid single filename without path separators.")

    dst = src.parent / clean_name
    if dst.exists() and not overwrite:
        raise FileExistsError(f"Destination already exists: {dst}")

    if dst.exists() and overwrite:
        if dst.is_dir():
            raise IsADirectoryError(f"Cannot overwrite existing directory: {dst}")
        dst.unlink()

    src.rename(dst)
    return {"ok": True, "old_path": str(src), "new_path": str(dst)}


def move_file(path: str, destination: str, overwrite: bool = False) -> dict[str, Any]:
    """Move a file or directory to a destination path or directory."""
    src = _resolve_path(path)
    if not src.exists():
        raise FileNotFoundError(f"Source path not found: {src}")

    dst_raw = _resolve_path(destination)
    target = (dst_raw / src.name) if dst_raw.is_dir() else dst_raw
    target.parent.mkdir(parents=True, exist_ok=True)

    if target.exists():
        if not overwrite:
            raise FileExistsError(f"Destination already exists: {target}")
        if target.is_dir():
            raise IsADirectoryError(f"Cannot overwrite existing directory: {target}")
        target.unlink()

    shutil.move(str(src), str(target))
    return {"ok": True, "old_path": str(src), "new_path": str(target)}


def copy_file(path: str, destination: str, overwrite: bool = False) -> dict[str, Any]:
    """Copy a file or directory to a destination path or directory."""
    src = _resolve_path(path)
    if not src.exists():
        raise FileNotFoundError(f"Source path not found: {src}")

    dst_raw = _resolve_path(destination)
    target = (dst_raw / src.name) if dst_raw.is_dir() else dst_raw
    target.parent.mkdir(parents=True, exist_ok=True)

    if target.exists() and not overwrite:
        raise FileExistsError(f"Destination already exists: {target}")

    if src.is_dir():
        shutil.copytree(str(src), str(target), dirs_exist_ok=overwrite)
    else:
        shutil.copy2(str(src), str(target))

    return {"ok": True, "src_path": str(src), "dst_path": str(target)}


def delete_file(path: str, use_trash: bool = True) -> dict[str, Any]:
    """Delete a file or empty/non-empty directory, preferring Recycle Bin when available."""
    target = _resolve_path(path)
    if not target.exists():
        raise FileNotFoundError(f"Path not found: {target}")

    if use_trash:
        try:
            from send2trash import send2trash

            send2trash(str(target))
            return {"ok": True, "path": str(target), "trashed": True}
        except ImportError:
            pass

    if target.is_dir():
        shutil.rmtree(str(target))
    else:
        target.unlink()
    return {"ok": True, "path": str(target), "trashed": False}


def _categorize_extension(ext: str) -> str:
    if not ext:
        return "Other"
    return EXTENSION_CATEGORIES.get(ext.lower(), "Other")


def build_organize_plan(directory: str) -> dict[str, Any]:
    """Build a non-destructive extension-grouped organization plan requiring explicit approval."""
    root = _resolve_path(directory)
    if not root.exists() or not root.is_dir():
        raise FileNotFoundError(f"Directory not found: {root}")

    operations: list[dict[str, str]] = []
    groups: dict[str, int] = {}

    with os.scandir(root) as it:
        entries = sorted(it, key=lambda e: e.name.lower())

    for entry in entries:
        try:
            if not entry.is_file(follow_symlinks=False):
                continue
        except OSError:
            continue

        src = Path(entry.path)
        ext = src.suffix.lower()
        category = _categorize_extension(ext)
        dst = root / category / src.name
        if src == dst:
            continue

        groups[category] = groups.get(category, 0) + 1
        operations.append(
            {
                "action": "move",
                "src": str(src),
                "dst": str(dst),
                "category": category,
                "extension": ext,
            }
        )

    return {
        "ok": True,
        "plan_id": str(uuid.uuid4()),
        "directory": str(root),
        "requires_approval": True,
        "approved": False,
        "count": len(operations),
        "total_files": len(operations),
        "groups": groups,
        "moves": operations,
        "operations": operations,
    }


def execute_organize_plan(plan: dict[str, Any], approved: bool = False) -> dict[str, Any]:
    """Execute a previously built organize plan only after explicit approval. Never deletes files."""
    if not (approved or plan.get("approved") is True):
        raise PermissionError("Organize plan requires explicit approval before execution.")

    operations = plan.get("moves") or plan.get("operations") or []
    moved: list[dict[str, str]] = []
    skipped: list[dict[str, str]] = []
    errors: list[dict[str, str]] = []

    for op in operations:
        action = op.get("action", "move")
        if action != "move":
            skipped.append({"src": str(op.get("src", "")), "reason": "unsupported_action"})
            continue

        src = _resolve_path(op["src"])
        dst = _resolve_path(op["dst"])

        if not src.exists():
            skipped.append({"src": str(src), "reason": "source_missing"})
            continue
        if dst.exists():
            skipped.append({"src": str(src), "dst": str(dst), "reason": "destination_exists"})
            continue

        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            moved.append({"src": str(src), "dst": str(dst), "category": str(op.get("category", ""))})
        except OSError as exc:
            errors.append({"src": str(src), "dst": str(dst), "error": str(exc)})

    return {
        "ok": len(errors) == 0,
        "plan_id": plan.get("plan_id", ""),
        "moved_count": len(moved),
        "skipped_count": len(skipped),
        "error_count": len(errors),
        "moved": moved,
        "skipped": skipped,
        "errors": errors,
    }
