"""SQLite persistence layer for sync ledger, conflicts, webhooks, digests, and custom rules."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


@dataclass
class SyncRecord:
    """Tracks the last-synced state of a Memo <-> Markdown file pair."""

    memo_uid: str
    memo_name: str
    file_path: str
    last_content_hash: str
    last_memo_update: str
    last_file_mtime: float
    last_synced_at: str
    status: str = "synced"
    conflict_path: str = ""
    error_message: str = ""
    local_content: str = ""
    remote_content: str = ""
    local_updated_at: str = ""
    remote_updated_at: str = ""


class SyncStateStore:
    """SQLite persistence for `sync_ledger`, `webhook_deliveries`, `digest_runs`, and `custom_rules`."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path).expanduser()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _ensure_columns(
        self, conn: sqlite3.Connection, table: str, columns: dict[str, str]
    ) -> None:
        existing = {
            row["name"]
            for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
        }
        for col_name, col_def in columns.items():
            if col_name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}")

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sync_ledger (
                    memo_uid TEXT PRIMARY KEY,
                    memo_name TEXT NOT NULL,
                    file_path TEXT NOT NULL UNIQUE,
                    last_content_hash TEXT NOT NULL,
                    last_memo_update TEXT NOT NULL,
                    last_file_mtime REAL NOT NULL,
                    last_synced_at TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'synced',
                    conflict_path TEXT NOT NULL DEFAULT '',
                    error_message TEXT NOT NULL DEFAULT '',
                    local_content TEXT NOT NULL DEFAULT '',
                    remote_content TEXT NOT NULL DEFAULT '',
                    local_updated_at TEXT NOT NULL DEFAULT '',
                    remote_updated_at TEXT NOT NULL DEFAULT ''
                )
                """
            )
            self._ensure_columns(
                conn,
                "sync_ledger",
                {
                    "local_content": "TEXT NOT NULL DEFAULT ''",
                    "remote_content": "TEXT NOT NULL DEFAULT ''",
                    "local_updated_at": "TEXT NOT NULL DEFAULT ''",
                    "remote_updated_at": "TEXT NOT NULL DEFAULT ''",
                },
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS webhook_deliveries (
                    webhook_id TEXT PRIMARY KEY,
                    event_type TEXT NOT NULL,
                    memo_uid TEXT NOT NULL,
                    status TEXT NOT NULL,
                    signature_valid INTEGER NOT NULL DEFAULT 1,
                    results_json TEXT NOT NULL DEFAULT '[]',
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    error_message TEXT NOT NULL DEFAULT '',
                    received_at TEXT NOT NULL
                )
                """
            )
            self._ensure_columns(
                conn,
                "webhook_deliveries",
                {
                    "payload_json": "TEXT NOT NULL DEFAULT '{}'",
                    "error_message": "TEXT NOT NULL DEFAULT ''",
                },
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS digest_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    days INTEGER NOT NULL,
                    memo_count INTEGER NOT NULL,
                    posted INTEGER NOT NULL,
                    created_uid TEXT NOT NULL DEFAULT '',
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS custom_rules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    tag TEXT NOT NULL,
                    action_type TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    config_json TEXT NOT NULL DEFAULT '{}',
                    enabled INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                )
                """
            )
            count = conn.execute("SELECT COUNT(*) FROM custom_rules").fetchone()[0]
            if count == 0:
                now_iso = datetime.now(UTC).isoformat()
                defaults = [
                    (
                        "#clip",
                        "url_summary",
                        "Auto-summarizes links in #clip memos and posts a comment.",
                        "{}",
                        1,
                        now_iso,
                    ),
                    (
                        "#todo",
                        "todo_export",
                        "Extracts - [ ] checkboxes to todos.json and todos.md.",
                        "{}",
                        1,
                        now_iso,
                    ),
                    (
                        "#digest",
                        "append_tag",
                        "Marks rollup summaries for scheduled AI digests.",
                        '{"tag": "#archived-digest"}',
                        1,
                        now_iso,
                    ),
                ]
                conn.executemany(
                    """
                    INSERT INTO custom_rules (
                        tag, action_type, description, config_json, enabled, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    defaults,
                )

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> SyncRecord:
        return SyncRecord(
            memo_uid=row["memo_uid"],
            memo_name=row["memo_name"],
            file_path=row["file_path"],
            last_content_hash=row["last_content_hash"],
            last_memo_update=row["last_memo_update"],
            last_file_mtime=float(row["last_file_mtime"]),
            last_synced_at=row["last_synced_at"],
            status=row["status"],
            conflict_path=row["conflict_path"],
            error_message=row["error_message"],
            local_content=row["local_content"],
            remote_content=row["remote_content"],
            local_updated_at=row["local_updated_at"],
            remote_updated_at=row["remote_updated_at"],
        )

    def get_by_uid(self, memo_uid: str) -> SyncRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM sync_ledger WHERE memo_uid = ?", (memo_uid,)
            ).fetchone()
            return self._row_to_record(row) if row else None

    def get_by_path(self, file_path: str | Path) -> SyncRecord | None:
        resolved = str(Path(file_path).resolve())
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM sync_ledger WHERE file_path = ?", (resolved,)
            ).fetchone()
            return self._row_to_record(row) if row else None

    def list_all(self) -> list[SyncRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM sync_ledger ORDER BY last_synced_at DESC"
            ).fetchall()
            return [self._row_to_record(r) for r in rows]

    def list_conflicts(self) -> list[SyncRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM sync_ledger WHERE status = 'conflict' ORDER BY last_synced_at DESC"
            ).fetchall()
            return [self._row_to_record(r) for r in rows]

    def upsert(self, record: SyncRecord) -> None:
        now_iso = record.last_synced_at or datetime.now(UTC).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO sync_ledger (
                    memo_uid, memo_name, file_path,
                    last_content_hash, last_memo_update,
                    last_file_mtime, last_synced_at,
                    status, conflict_path, error_message,
                    local_content, remote_content,
                    local_updated_at, remote_updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(memo_uid) DO UPDATE SET
                    memo_name = excluded.memo_name,
                    file_path = excluded.file_path,
                    last_content_hash = excluded.last_content_hash,
                    last_memo_update = excluded.last_memo_update,
                    last_file_mtime = excluded.last_file_mtime,
                    last_synced_at = excluded.last_synced_at,
                    status = excluded.status,
                    conflict_path = excluded.conflict_path,
                    error_message = excluded.error_message,
                    local_content = excluded.local_content,
                    remote_content = excluded.remote_content,
                    local_updated_at = excluded.local_updated_at,
                    remote_updated_at = excluded.remote_updated_at
                """,
                (
                    record.memo_uid,
                    record.memo_name,
                    str(Path(record.file_path).resolve()),
                    record.last_content_hash,
                    record.last_memo_update,
                    record.last_file_mtime,
                    now_iso,
                    record.status,
                    record.conflict_path,
                    record.error_message,
                    record.local_content,
                    record.remote_content,
                    record.local_updated_at,
                    record.remote_updated_at,
                ),
            )

    def has_webhook_delivery(self, webhook_id: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM webhook_deliveries WHERE webhook_id = ?", (webhook_id,)
            ).fetchone()
            return row is not None

    def record_webhook_delivery(
        self,
        webhook_id: str,
        event_type: str,
        memo_uid: str,
        status: str,
        signature_valid: bool,
        results: list[dict[str, Any]] | None = None,
        payload: dict[str, Any] | None = None,
        error_message: str = "",
    ) -> None:
        now_iso = datetime.now(UTC).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO webhook_deliveries (
                    webhook_id, event_type, memo_uid, status,
                    signature_valid, results_json, payload_json,
                    error_message, received_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    webhook_id,
                    event_type,
                    memo_uid,
                    status,
                    1 if signature_valid else 0,
                    json.dumps(results or []),
                    json.dumps(payload or {}),
                    error_message,
                    now_iso,
                ),
            )

    @staticmethod
    def _row_to_delivery(r: sqlite3.Row) -> dict[str, Any]:
        return {
            "webhook_id": r["webhook_id"],
            "event_type": r["event_type"],
            "memo_uid": r["memo_uid"],
            "status": r["status"],
            "signature_valid": bool(r["signature_valid"]),
            "results": json.loads(r["results_json"] or "[]"),
            "payload": json.loads(r["payload_json"] or "{}"),
            "error_message": r["error_message"],
            "received_at": r["received_at"],
        }

    def get_webhook_delivery(self, webhook_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM webhook_deliveries WHERE webhook_id = ?", (webhook_id,)
            ).fetchone()
            return self._row_to_delivery(row) if row else None

    def list_webhook_deliveries(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM webhook_deliveries ORDER BY received_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [self._row_to_delivery(r) for r in rows]

    def record_digest_run(
        self,
        days: int,
        memo_count: int,
        posted: bool,
        content: str,
        created_uid: str = "",
    ) -> None:
        now_iso = datetime.now(UTC).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO digest_runs (
                    days, memo_count, posted, created_uid, content, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (days, memo_count, 1 if posted else 0, created_uid, content, now_iso),
            )

    def list_digest_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM digest_runs ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [
                {
                    "id": r["id"],
                    "days": r["days"],
                    "memo_count": r["memo_count"],
                    "posted": bool(r["posted"]),
                    "created_uid": r["created_uid"],
                    "content": r["content"],
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

    @staticmethod
    def _row_to_rule(r: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": r["id"],
            "tag": r["tag"],
            "action_type": r["action_type"],
            "description": r["description"],
            "config": json.loads(r["config_json"] or "{}"),
            "enabled": bool(r["enabled"]),
            "created_at": r["created_at"],
        }

    def list_custom_rules(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM custom_rules ORDER BY id ASC"
            ).fetchall()
            return [self._row_to_rule(r) for r in rows]

    def get_custom_rule(self, rule_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM custom_rules WHERE id = ?", (rule_id,)
            ).fetchone()
            return self._row_to_rule(row) if row else None

    def create_custom_rule(
        self,
        tag: str,
        action_type: str,
        description: str = "",
        config: dict[str, Any] | None = None,
        enabled: bool = True,
    ) -> dict[str, Any]:
        normalized_tag = tag if tag.startswith("#") else f"#{tag}"
        now_iso = datetime.now(UTC).isoformat()
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO custom_rules (
                    tag, action_type, description, config_json, enabled, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    normalized_tag,
                    action_type,
                    description,
                    json.dumps(config or {}),
                    1 if enabled else 0,
                    now_iso,
                ),
            )
            rule_id = cur.lastrowid
        created = self.get_custom_rule(int(rule_id))
        assert created is not None
        return created

    def update_custom_rule(
        self,
        rule_id: int,
        *,
        tag: str | None = None,
        action_type: str | None = None,
        description: str | None = None,
        config: dict[str, Any] | None = None,
        enabled: bool | None = None,
    ) -> dict[str, Any] | None:
        existing = self.get_custom_rule(rule_id)
        if existing is None:
            return None
        new_tag = (
            (tag if tag.startswith("#") else f"#{tag}")
            if tag is not None
            else existing["tag"]
        )
        new_action = action_type if action_type is not None else existing["action_type"]
        new_desc = description if description is not None else existing["description"]
        new_cfg = config if config is not None else existing["config"]
        new_enabled = enabled if enabled is not None else existing["enabled"]
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE custom_rules
                SET tag = ?, action_type = ?, description = ?, config_json = ?, enabled = ?
                WHERE id = ?
                """,
                (
                    new_tag,
                    new_action,
                    new_desc,
                    json.dumps(new_cfg),
                    1 if new_enabled else 0,
                    rule_id,
                ),
            )
        return self.get_custom_rule(rule_id)

    def delete_custom_rule(self, rule_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM custom_rules WHERE id = ?", (rule_id,))
            return cur.rowcount > 0
