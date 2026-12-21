"""SQLite persistent storage for VORA (conversations, messages, registries, preferences, docs, tasks)."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from pathlib import Path
from typing import Any, Optional

from backend.app.models import (
    MemoryCategory,
    MemoryItem,
    Settings,
    SettingsUpdate,
    TaskStatus,
    utc_now_iso,
)

DEFAULT_DB_PATH = Path(__file__).resolve().parents[1] / "data" / "vora.db"


class Database:
    """Thread-safe SQLite persistence layer with CRUD, search, and delete controls."""

    def __init__(self, db_path: str | Path = DEFAULT_DB_PATH) -> None:
        self.db_path = str(db_path)
        self._lock = threading.RLock()
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._init_schema()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.executescript(
                """
                PRAGMA foreign_keys = ON;

                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    topic TEXT NOT NULL DEFAULT 'general',
                    pinned INTEGER NOT NULL DEFAULT 0,
                    saved INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    intent TEXT DEFAULT '',
                    tokens INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS website_registry (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    url TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'general',
                    description TEXT NOT NULL DEFAULT '',
                    last_visited TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS app_registry (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    executable TEXT NOT NULL,
                    application_type TEXT NOT NULL DEFAULT 'win32',
                    category TEXT NOT NULL DEFAULT 'general',
                    aliases_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL,
                    discovery_source TEXT NOT NULL DEFAULT 'legacy',
                    launch_method TEXT NOT NULL DEFAULT 'executable',
                    last_opened_at TEXT,
                    last_process_name TEXT NOT NULL DEFAULT '',
                    is_custom INTEGER NOT NULL DEFAULT 1
                );

                CREATE TABLE IF NOT EXISTS preferences (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS generated_documents (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    format TEXT NOT NULL,
                    mode TEXT NOT NULL DEFAULT 'fast',
                    path TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS task_history (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    intent TEXT NOT NULL,
                    status TEXT NOT NULL,
                    progress INTEGER NOT NULL DEFAULT 0,
                    steps_json TEXT NOT NULL DEFAULT '[]',
                    error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS activity_log (
                    id TEXT PRIMARY KEY,
                    event_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    detail TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'ok',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_activity_log_created
                    ON activity_log (created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_messages_conversation
                    ON messages (conversation_id, created_at);
                CREATE INDEX IF NOT EXISTS idx_task_history_updated
                    ON task_history (updated_at DESC);
                """
            )
            self._conn.commit()
            cols = {r["name"] for r in cur.execute("PRAGMA table_info(app_registry)").fetchall()}
            if "application_type" not in cols:
                cur.execute("ALTER TABLE app_registry ADD COLUMN application_type TEXT NOT NULL DEFAULT 'win32'")
            app_columns = {
                "discovery_source": "TEXT NOT NULL DEFAULT 'legacy'",
                "launch_method": "TEXT NOT NULL DEFAULT 'executable'",
                "last_opened_at": "TEXT",
                "last_process_name": "TEXT NOT NULL DEFAULT ''",
                "is_custom": "INTEGER NOT NULL DEFAULT 1",
            }
            for name, definition in app_columns.items():
                if name not in cols:
                    cur.execute(f"ALTER TABLE app_registry ADD COLUMN {name} {definition}")
            self._conn.commit()

    # ------------------------------------------------------------------
    # Conversations & Messages
    # ------------------------------------------------------------------

    def create_conversation(
        self, title: str = "New Conversation", topic: str = "general", conv_id: Optional[str] = None
    ) -> dict[str, Any]:
        cid = conv_id or f"conv-{uuid.uuid4().hex[:12]}"
        now = utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT OR IGNORE INTO conversations (id, title, topic, pinned, saved, created_at, updated_at)
                VALUES (?, ?, ?, 0, 0, ?, ?)
                """,
                (cid, title, topic, now, now),
            )
            self._conn.commit()
            return self.get_conversation(cid)  # type: ignore[return-value]

    def get_conversation(self, conv_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM conversations WHERE id = ?", (conv_id,)).fetchone()
            return dict(row) if row else None

    def list_conversations(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM conversations ORDER BY pinned DESC, updated_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def delete_conversation(self, conv_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM conversations WHERE id = ?", (conv_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def add_message(
        self,
        conversation_id: str,
        role: str,
        content: str,
        intent: str = "",
        tokens: int = 0,
        msg_id: Optional[str] = None,
    ) -> dict[str, Any]:
        if not self.get_conversation(conversation_id):
            title = content[:48].strip() or "New Conversation"
            self.create_conversation(title=title, conv_id=conversation_id)
        mid = msg_id or f"msg-{uuid.uuid4().hex[:12]}"
        now = utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO messages (id, conversation_id, role, content, intent, tokens, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (mid, conversation_id, role, content, intent, tokens, now),
            )
            self._conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (now, conversation_id),
            )
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM messages WHERE id = ?", (mid,)).fetchone()
            return dict(row)  # type: ignore[arg-type]

    def get_messages(self, conversation_id: str, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM messages WHERE conversation_id = ? ORDER BY created_at ASC LIMIT ?",
                (conversation_id, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    def delete_message(self, msg_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM messages WHERE id = ?", (msg_id,))
            self._conn.commit()
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Website Registry
    # ------------------------------------------------------------------

    def upsert_website(
        self,
        name: str,
        url: str,
        category: str = "general",
        description: str = "",
        site_id: Optional[str] = None,
    ) -> dict[str, Any]:
        sid = site_id or f"web-{uuid.uuid4().hex[:10]}"
        now = utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO website_registry (id, name, url, category, description, last_visited, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name=excluded.name, url=excluded.url, category=excluded.category,
                    description=excluded.description, last_visited=excluded.last_visited
                """,
                (sid, name, url, category, description, now, now),
            )
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM website_registry WHERE id = ?", (sid,)).fetchone()
            return dict(row)  # type: ignore[arg-type]

    def list_websites(self, query: str = "") -> list[dict[str, Any]]:
        with self._lock:
            if query:
                like = f"%{query}%"
                rows = self._conn.execute(
                    "SELECT * FROM website_registry WHERE name LIKE ? OR url LIKE ? OR description LIKE ? ORDER BY created_at DESC",
                    (like, like, like),
                ).fetchall()
            else:
                rows = self._conn.execute("SELECT * FROM website_registry ORDER BY created_at DESC").fetchall()
            return [dict(r) for r in rows]

    def delete_website(self, site_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM website_registry WHERE id = ?", (site_id,))
            self._conn.commit()
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # App Registry
    # ------------------------------------------------------------------

    def upsert_app(
        self,
        name: str,
        executable: str,
        category: str = "general",
        aliases: Optional[list[str]] = None,
        app_id: Optional[str] = None,
        application_type: str = "win32",
        discovery_source: str = "custom",
        launch_method: Optional[str] = None,
    ) -> dict[str, Any]:
        if not name.strip() or not executable.strip():
            raise ValueError("Application name and launch identifier must not be empty.")
        if launch_method is None:
            launch_method = (
                "uwp_appsfolder"
                if application_type == "uwp"
                else "startfile"
                if Path(executable).suffix.lower() == ".lnk"
                else "executable"
            )
        now = utc_now_iso()
        with self._lock:
            if app_id is None:
                existing = self._conn.execute(
                    "SELECT id FROM app_registry WHERE name = ? COLLATE NOCASE ORDER BY is_custom DESC LIMIT 1",
                    (name.strip(),),
                ).fetchone()
                app_id = str(existing["id"]) if existing else None
            aid = app_id or f"app-{uuid.uuid4().hex[:10]}"
            self._conn.execute(
                """
                INSERT INTO app_registry (
                    id, name, executable, application_type, category, aliases_json,
                    created_at, discovery_source, launch_method, is_custom
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                ON CONFLICT(id) DO UPDATE SET
                    name=excluded.name, executable=excluded.executable,
                    application_type=excluded.application_type,
                    category=excluded.category, aliases_json=excluded.aliases_json,
                    discovery_source=excluded.discovery_source,
                    launch_method=excluded.launch_method, is_custom=1,
                    last_process_name=CASE
                        WHEN app_registry.executable != excluded.executable THEN ''
                        ELSE app_registry.last_process_name
                    END
                """,
                (
                    aid,
                    name.strip(),
                    executable.strip(),
                    application_type,
                    category,
                    json.dumps(aliases or []),
                    now,
                    discovery_source,
                    launch_method,
                ),
            )
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM app_registry WHERE id = ?", (aid,)).fetchone()
            return dict(row)  # type: ignore[arg-type]

    def sync_discovered_apps(self, apps: list[dict[str, Any]]) -> int:
        now = utc_now_iso()
        count = 0
        with self._lock:
            for app in apps:
                display_name = str(app.get("display_name") or app.get("name") or "").strip()
                launch_id = str(app.get("launch_identifier") or app.get("executable") or "").strip()
                if not display_name or not launch_id:
                    continue
                app_type = str(app.get("application_type") or "win32")
                category = str(app.get("category") or "general")
                aliases = app.get("aliases") or []
                source = str(app.get("discovery_source") or "unknown")
                launch_method = str(
                    app.get("launch_method")
                    or (
                        "uwp_appsfolder"
                        if app_type == "uwp"
                        else "startfile"
                        if launch_id.lower().endswith(".lnk")
                        else "executable"
                    )
                )
                custom = self._conn.execute(
                    "SELECT 1 FROM app_registry WHERE name = ? COLLATE NOCASE AND is_custom = 1 LIMIT 1",
                    (display_name,),
                ).fetchone()
                if custom:
                    continue
                aid = f"app-{uuid.uuid5(uuid.NAMESPACE_DNS, f'{app_type}:{display_name.lower()}').hex[:12]}"
                self._conn.execute(
                    """
                    INSERT INTO app_registry (
                        id, name, executable, application_type, category, aliases_json,
                        created_at, discovery_source, launch_method, is_custom
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                    ON CONFLICT(id) DO UPDATE SET
                        name=excluded.name, executable=excluded.executable,
                        application_type=excluded.application_type,
                        category=excluded.category,
                        aliases_json=excluded.aliases_json,
                        discovery_source=excluded.discovery_source,
                        launch_method=excluded.launch_method,
                        last_process_name=CASE
                            WHEN app_registry.executable != excluded.executable THEN ''
                            ELSE app_registry.last_process_name
                        END
                    WHERE app_registry.is_custom = 0
                    """,
                    (
                        aid,
                        display_name,
                        launch_id,
                        app_type,
                        category,
                        json.dumps(aliases),
                        now,
                        source,
                        launch_method,
                    ),
                )
                count += 1
            self._conn.commit()
        return count

    def find_app(self, name_or_alias: str) -> Optional[dict[str, Any]]:
        query = name_or_alias.strip().casefold()
        if not query:
            return None
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM app_registry ORDER BY is_custom DESC, name COLLATE NOCASE"
            ).fetchall()
            for row in rows:
                record = dict(row)
                aliases = json.loads(record.get("aliases_json") or "[]")
                if record["name"].casefold() == query or any(
                    str(alias).strip().casefold() == query for alias in aliases
                ):
                    return record
        return None

    def list_custom_apps(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM app_registry WHERE is_custom = 1 ORDER BY name COLLATE NOCASE"
            ).fetchall()
            return [dict(row) for row in rows]

    def mark_app_opened(self, app_id: str, process_name: str = "") -> None:
        with self._lock:
            self._conn.execute(
                """
                UPDATE app_registry
                SET last_opened_at = ?, last_process_name = COALESCE(NULLIF(?, ''), last_process_name)
                WHERE id = ?
                """,
                (utc_now_iso(), process_name, app_id),
            )
            self._conn.commit()

    def app_metadata_by_name(self) -> dict[str, dict[str, Any]]:
        """One query for the per-app fields the application list needs."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT name, last_opened_at, is_custom FROM app_registry"
            ).fetchall()
        return {str(row["name"]).casefold(): dict(row) for row in rows}

    def list_apps(self, query: str = "") -> list[dict[str, Any]]:
        with self._lock:
            if query:
                like = f"%{query}%"
                rows = self._conn.execute(
                    "SELECT * FROM app_registry WHERE name LIKE ? OR executable LIKE ? ORDER BY name ASC",
                    (like, like),
                ).fetchall()
            else:
                rows = self._conn.execute("SELECT * FROM app_registry ORDER BY name ASC").fetchall()
            return [dict(r) for r in rows]

    def delete_app(self, app_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM app_registry WHERE id = ?", (app_id,))
            self._conn.commit()
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Preferences & Settings
    # ------------------------------------------------------------------

    def set_preference(self, key: str, value: Any) -> dict[str, Any]:
        now = utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO preferences (key, value_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json, updated_at=excluded.updated_at
                """,
                (key, json.dumps(value), now),
            )
            self._conn.commit()
            return {"key": key, "value": value, "updated_at": now}

    def get_preference(self, key: str, default: Any = None) -> Any:
        with self._lock:
            row = self._conn.execute("SELECT value_json FROM preferences WHERE key = ?", (key,)).fetchone()
            if not row:
                return default
            return json.loads(row["value_json"])

    def delete_preference(self, key: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM preferences WHERE key = ?", (key,))
            self._conn.commit()
            return cur.rowcount > 0

    def get_settings(self) -> Settings:
        stored = self.get_preference("vora_settings", {})
        if isinstance(stored, dict):
            return Settings(**stored)
        return Settings()

    def update_settings(self, patch: SettingsUpdate) -> Settings:
        current = self.get_settings()
        updated_data = current.model_dump()
        for k, v in patch.model_dump(exclude_none=True).items():
            updated_data[k] = v
        new_settings = Settings(**updated_data)
        self.set_preference("vora_settings", new_settings.model_dump())
        return new_settings

    # ------------------------------------------------------------------
    # Generated Documents
    # ------------------------------------------------------------------

    def record_document(
        self,
        title: str,
        fmt: str,
        path: str,
        mode: str = "fast",
        size_bytes: int = 0,
        doc_id: Optional[str] = None,
    ) -> dict[str, Any]:
        did = doc_id or f"doc-{uuid.uuid4().hex[:10]}"
        now = utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO generated_documents (id, title, format, mode, path, size_bytes, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (did, title, fmt, mode, path, size_bytes, now),
            )
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM generated_documents WHERE id = ?", (did,)).fetchone()
            return dict(row)  # type: ignore[arg-type]

    def list_documents(self, query: str = "") -> list[dict[str, Any]]:
        with self._lock:
            if query:
                like = f"%{query}%"
                rows = self._conn.execute(
                    "SELECT * FROM generated_documents WHERE title LIKE ? OR path LIKE ? ORDER BY created_at DESC",
                    (like, like),
                ).fetchall()
            else:
                rows = self._conn.execute("SELECT * FROM generated_documents ORDER BY created_at DESC").fetchall()
            return [dict(r) for r in rows]

    def delete_document(self, doc_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM generated_documents WHERE id = ?", (doc_id,))
            self._conn.commit()
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Task History
    # ------------------------------------------------------------------

    def save_task(self, task: TaskStatus) -> None:
        steps_json = json.dumps([s.model_dump() for s in task.steps])
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO task_history (id, title, intent, status, progress, steps_json, error, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    status=excluded.status, progress=excluded.progress,
                    steps_json=excluded.steps_json, error=excluded.error, updated_at=excluded.updated_at
                """,
                (
                    task.task_id,
                    task.title,
                    task.intent,
                    task.status.value,
                    task.progress,
                    steps_json,
                    task.error,
                    task.created_at,
                    task.updated_at,
                ),
            )
            self._conn.commit()

    def list_tasks(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM task_history ORDER BY updated_at DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def delete_task(self, task_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM task_history WHERE id = ?", (task_id,))
            self._conn.commit()
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Activity Log
    # ------------------------------------------------------------------

    def record_activity(
        self,
        event_type: str,
        title: str = "",
        detail: str = "",
        status: str = "ok",
        metadata: Optional[dict[str, Any]] = None,
        application: str = "",
        **extra: Any,
    ) -> dict[str, Any]:
        aid = f"act-{uuid.uuid4().hex[:10]}"
        now = utc_now_iso()
        resolved_title = title or (f"{event_type}: {application}" if application else event_type)
        merged_meta = dict(metadata or {})
        if application:
            merged_meta["application"] = application
        if extra:
            merged_meta.update(extra)
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO activity_log (id, event_type, title, detail, status, metadata_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (aid, event_type, resolved_title, detail, status, json.dumps(merged_meta), now),
            )
            self._conn.commit()
            return {
                "id": aid,
                "event_type": event_type,
                "title": resolved_title,
                "application": application,
                "detail": detail,
                "status": status,
                "metadata": merged_meta,
                "created_at": now,
            }

    def list_activities(self, limit: int = 50, event_type: Optional[str] = None) -> list[dict[str, Any]]:
        with self._lock:
            if event_type:
                rows = self._conn.execute(
                    "SELECT * FROM activity_log WHERE event_type = ? ORDER BY created_at DESC LIMIT ?",
                    (event_type, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM activity_log ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [
                {
                    "id": r["id"],
                    "event_type": r["event_type"],
                    "title": r["title"],
                    "detail": r["detail"],
                    "status": r["status"],
                    "metadata": json.loads(r["metadata_json"]),
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

    # ------------------------------------------------------------------
    # Unified Memory Search & Delete
    # ------------------------------------------------------------------

    def search_memory(self, query: str = "", category: Optional[str] = None) -> list[MemoryItem]:
        q = query.strip().lower()
        items: list[MemoryItem] = []

        def matches(*fields: Any) -> bool:
            if not q:
                return True
            return any(q in str(f or "").lower() for f in fields)

        with self._lock:
            cats = [category] if category else [c.value for c in MemoryCategory]

            if MemoryCategory.CONVERSATIONS.value in cats:
                for r in self._conn.execute("SELECT * FROM conversations ORDER BY updated_at DESC").fetchall():
                    if matches(r["title"], r["topic"]):
                        items.append(
                            MemoryItem(
                                id=r["id"],
                                category=MemoryCategory.CONVERSATIONS.value,
                                title=r["title"],
                                content=f"Topic: {r['topic']}",
                                metadata={"pinned": bool(r["pinned"]), "saved": bool(r["saved"])},
                                created_at=r["created_at"],
                                updated_at=r["updated_at"],
                            )
                        )

            if MemoryCategory.MESSAGES.value in cats:
                for r in self._conn.execute("SELECT * FROM messages ORDER BY created_at DESC LIMIT 200").fetchall():
                    if matches(r["content"], r["intent"], r["role"]):
                        items.append(
                            MemoryItem(
                                id=r["id"],
                                category=MemoryCategory.MESSAGES.value,
                                title=f"{r['role']} ({r['intent'] or 'chat'})",
                                content=r["content"],
                                metadata={"conversation_id": r["conversation_id"], "tokens": r["tokens"]},
                                created_at=r["created_at"],
                                updated_at=r["created_at"],
                            )
                        )

            if MemoryCategory.WEBSITES.value in cats:
                for r in self._conn.execute("SELECT * FROM website_registry ORDER BY created_at DESC").fetchall():
                    if matches(r["name"], r["url"], r["description"]):
                        items.append(
                            MemoryItem(
                                id=r["id"],
                                category=MemoryCategory.WEBSITES.value,
                                title=r["name"],
                                content=r["url"],
                                metadata={"category": r["category"], "description": r["description"]},
                                created_at=r["created_at"],
                                updated_at=r["last_visited"] or r["created_at"],
                            )
                        )

            if MemoryCategory.APPS.value in cats:
                for r in self._conn.execute("SELECT * FROM app_registry ORDER BY name ASC").fetchall():
                    if matches(r["name"], r["executable"], r["aliases_json"]):
                        items.append(
                            MemoryItem(
                                id=r["id"],
                                category=MemoryCategory.APPS.value,
                                title=r["name"],
                                content=r["executable"],
                                metadata={"category": r["category"], "aliases": json.loads(r["aliases_json"])},
                                created_at=r["created_at"],
                                updated_at=r["created_at"],
                            )
                        )

            if MemoryCategory.PREFERENCES.value in cats:
                for r in self._conn.execute("SELECT * FROM preferences ORDER BY updated_at DESC").fetchall():
                    if matches(r["key"], r["value_json"]):
                        items.append(
                            MemoryItem(
                                id=r["key"],
                                category=MemoryCategory.PREFERENCES.value,
                                title=r["key"],
                                content=r["value_json"],
                                metadata={},
                                created_at=r["updated_at"],
                                updated_at=r["updated_at"],
                            )
                        )

            if MemoryCategory.DOCUMENTS.value in cats:
                for r in self._conn.execute("SELECT * FROM generated_documents ORDER BY created_at DESC").fetchall():
                    if matches(r["title"], r["path"], r["format"]):
                        items.append(
                            MemoryItem(
                                id=r["id"],
                                category=MemoryCategory.DOCUMENTS.value,
                                title=r["title"],
                                content=r["path"],
                                metadata={"format": r["format"], "mode": r["mode"], "size_bytes": r["size_bytes"]},
                                created_at=r["created_at"],
                                updated_at=r["created_at"],
                            )
                        )

            if MemoryCategory.TASKS.value in cats:
                for r in self._conn.execute("SELECT * FROM task_history ORDER BY updated_at DESC LIMIT 200").fetchall():
                    if matches(r["title"], r["intent"], r["status"]):
                        items.append(
                            MemoryItem(
                                id=r["id"],
                                category=MemoryCategory.TASKS.value,
                                title=r["title"],
                                content=f"{r['intent']} — {r['status']} ({r['progress']}%)",
                                metadata={"status": r["status"], "progress": r["progress"]},
                                created_at=r["created_at"],
                                updated_at=r["updated_at"],
                            )
                        )

        return items

    def delete_memory(self, category: str, item_id: str) -> bool:
        if category == MemoryCategory.CONVERSATIONS.value:
            return self.delete_conversation(item_id)
        if category == MemoryCategory.MESSAGES.value:
            return self.delete_message(item_id)
        if category == MemoryCategory.WEBSITES.value:
            return self.delete_website(item_id)
        if category == MemoryCategory.APPS.value:
            return self.delete_app(item_id)
        if category == MemoryCategory.PREFERENCES.value:
            return self.delete_preference(item_id)
        if category == MemoryCategory.DOCUMENTS.value:
            return self.delete_document(item_id)
        if category == MemoryCategory.TASKS.value:
            return self.delete_task(item_id)
        return False
