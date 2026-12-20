"""Bidirectional Markdown <-> Memos sync engine with conflict diff & attachment sync."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from watchdog.events import FileSystemEvent, FileSystemEventHandler
from watchdog.observers import Observer

from memos_pulse.client import Memo, MemosClient
from memos_pulse.config import SyncConfig
from memos_pulse.sync.frontmatter import (
    MemoDocument,
    content_hash,
    parse_markdown_file,
    render_markdown_file,
)
from memos_pulse.sync.state import SyncRecord, SyncStateStore

_ATTACHMENT_LINK_RE = re.compile(
    r"(!?\[[^\]]*\]\()((?:https?://[^)\s]+)?/(?:file/resources|o/r)/[^)\s]+)(\))"
)


@dataclass
class SyncReport:
    """Summary of a bidirectional sync pass."""

    pulled: int = 0
    pushed: int = 0
    created_remote: int = 0
    created_local: int = 0
    conflicts_detected: int = 0
    attachments_synced: int = 0
    unchanged: int = 0


def _is_ignored_path(path: Path, vault_dir: Path) -> bool:
    rel_parts = path.relative_to(vault_dir).parts
    if any(part.startswith(".") for part in rel_parts):
        return True
    if rel_parts and rel_parts[0] == "assets":
        return True
    return path.name.endswith(".conflict.md")


class SyncEngine:
    """Synchronizes local `.md` files in `vault_dir` with a Memos instance."""

    def __init__(
        self,
        client: MemosClient,
        config: SyncConfig,
        store: SyncStateStore | None = None,
    ) -> None:
        self.client = client
        self.config = config
        self.vault_dir = config.resolved_vault_dir
        self.vault_dir.mkdir(parents=True, exist_ok=True)
        self.assets_dir = self.vault_dir / "assets"
        self.store = store or SyncStateStore(config.resolved_db_path)
        self._lock = asyncio.Lock()
        self.last_report: SyncReport | None = None

    def _scan_markdown_files(self) -> list[Path]:
        files: list[Path] = []
        for path in sorted(self.vault_dir.rglob("*.md")):
            if path.is_file() and not _is_ignored_path(path, self.vault_dir):
                files.append(path.resolve())
        return files

    async def _localize_attachments(
        self, memo: Memo, report: SyncReport | None = None
    ) -> str:
        """Download referenced Memos attachments into `vault/assets/` and rewrite links."""
        content = memo.content or ""
        downloaded: dict[str, str] = {}

        async def _fetch_and_save(url_path: str, filename_hint: str = "") -> str:
            if url_path in downloaded:
                return downloaded[url_path]
            raw_name = filename_hint or url_path.rstrip("/").rsplit("/", 1)[-1]
            safe_name = Path(raw_name.split("?")[0]).name or "attachment.bin"
            self.assets_dir.mkdir(parents=True, exist_ok=True)
            target = self.assets_dir / safe_name
            if not target.exists():
                data = await self.client.download_attachment(url_path)
                target.write_bytes(data)
                if report is not None:
                    report.attachments_synced += 1
            rel_ref = f"assets/{safe_name}"
            downloaded[url_path] = rel_ref
            return rel_ref

        # 1. Rewrite inline Markdown links like ![alt](/file/resources/123/photo.png)
        matches = list(_ATTACHMENT_LINK_RE.finditer(content))
        for match in matches:
            url_path = match.group(2)
            rel_ref = await _fetch_and_save(url_path)
            content = content.replace(url_path, rel_ref)

        # 2. Handle structured attachments metadata if present
        for att in memo.attachments:
            att_name = str(att.get("name", ""))
            filename = str(att.get("filename", ""))
            external_link = str(att.get("externalLink", ""))
            url_path = external_link or (f"/file/{att_name}/{filename}" if att_name and filename else "")
            if url_path:
                rel_ref = await _fetch_and_save(url_path, filename_hint=filename)
                if rel_ref not in content:
                    content = f"{content.rstrip()}\n\n![]({rel_ref})".strip()

        return content

    def _write_memo_to_path(
        self,
        memo: Memo,
        target_path: Path,
        *,
        localized_content: str | None = None,
        status: str = "synced",
        conflict_path: str = "",
        local_content: str = "",
        remote_content: str = "",
        local_updated_at: str = "",
        remote_updated_at: str = "",
    ) -> SyncRecord:
        now_iso = datetime.now(UTC).isoformat()
        effective_memo = (
            memo.model_copy(update={"content": localized_content})
            if localized_content is not None
            else memo
        )
        doc = MemoDocument.from_memo(effective_memo, synced_at=now_iso)
        rendered = render_markdown_file(doc)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_text(rendered, encoding="utf-8")
        stat = target_path.stat()
        record = SyncRecord(
            memo_uid=memo.uid,
            memo_name=memo.name,
            file_path=str(target_path.resolve()),
            last_content_hash=content_hash(effective_memo.content),
            last_memo_update=memo.update_time or memo.create_time,
            last_file_mtime=stat.st_mtime,
            last_synced_at=now_iso,
            status=status,
            conflict_path=conflict_path,
            local_content=local_content,
            remote_content=remote_content,
            local_updated_at=local_updated_at,
            remote_updated_at=remote_updated_at,
        )
        self.store.upsert(record)
        return record

    def _write_conflict_copy(self, file_path: Path, doc: MemoDocument) -> Path:
        conflict_file = file_path.with_name(f"{file_path.stem}.conflict.md")
        conflict_file.write_text(render_markdown_file(doc), encoding="utf-8")
        return conflict_file

    def _collect_local_state(
        self,
    ) -> tuple[dict[str, tuple[Path, MemoDocument]], list[tuple[Path, MemoDocument]]]:
        local_by_uid: dict[str, tuple[Path, MemoDocument]] = {}
        untracked_local: list[tuple[Path, MemoDocument]] = []
        for file_path in self._scan_markdown_files():
            doc = parse_markdown_file(file_path.read_text(encoding="utf-8"))
            record = self.store.get_by_path(file_path)
            uid = doc.uid or (record.memo_uid if record else "")
            if uid:
                local_by_uid[uid] = (file_path, doc)
            else:
                untracked_local.append((file_path, doc))
        return local_by_uid, untracked_local

    async def pull_remote_changes(
        self,
        remote_by_uid: dict[str, Memo],
        local_by_uid: dict[str, tuple[Path, MemoDocument]],
        report: SyncReport,
        skip_uids: set[str] | None = None,
    ) -> None:
        for uid, memo in remote_by_uid.items():
            if skip_uids and uid in skip_uids:
                continue
            if memo.state and memo.state != "NORMAL":
                continue
            if uid not in local_by_uid:
                record = self.store.get_by_uid(uid)
                target = (
                    Path(record.file_path)
                    if record and Path(record.file_path).parent.exists()
                    else self.vault_dir / f"{uid}.md"
                )
                localized = await self._localize_attachments(memo, report)
                self._write_memo_to_path(memo, target, localized_content=localized)
                report.created_local += 1
                continue

            file_path, doc = local_by_uid[uid]
            record = self.store.get_by_uid(uid) or self.store.get_by_path(file_path)
            local_hash = content_hash(doc.content)
            remote_hash = content_hash(memo.content)

            if record is None:
                if local_hash == remote_hash:
                    localized = await self._localize_attachments(memo, report)
                    self._write_memo_to_path(memo, file_path, localized_content=localized)
                    report.unchanged += 1
                else:
                    conflict_file = self._write_conflict_copy(file_path, doc)
                    local_mtime = datetime.fromtimestamp(
                        file_path.stat().st_mtime, tz=UTC
                    ).isoformat()
                    localized = await self._localize_attachments(memo, report)
                    self._write_memo_to_path(
                        memo,
                        file_path,
                        localized_content=localized,
                        status="conflict",
                        conflict_path=str(conflict_file.resolve()),
                        local_content=doc.content,
                        remote_content=localized,
                        local_updated_at=local_mtime,
                        remote_updated_at=memo.update_time or memo.create_time,
                    )
                    report.conflicts_detected += 1
                    report.pulled += 1
                continue

            local_changed = local_hash != record.last_content_hash
            remote_changed = remote_hash != record.last_content_hash

            if not local_changed and not remote_changed:
                report.unchanged += 1
            elif remote_changed and not local_changed:
                localized = await self._localize_attachments(memo, report)
                self._write_memo_to_path(memo, file_path, localized_content=localized)
                report.pulled += 1
            elif local_changed and remote_changed:
                conflict_file = self._write_conflict_copy(file_path, doc)
                local_mtime = datetime.fromtimestamp(
                    file_path.stat().st_mtime, tz=UTC
                ).isoformat()
                localized = await self._localize_attachments(memo, report)
                self._write_memo_to_path(
                    memo,
                    file_path,
                    localized_content=localized,
                    status="conflict",
                    conflict_path=str(conflict_file.resolve()),
                    local_content=doc.content,
                    remote_content=localized,
                    local_updated_at=local_mtime,
                    remote_updated_at=memo.update_time or memo.create_time,
                )
                report.conflicts_detected += 1
                report.pulled += 1

    async def push_local_changes(
        self,
        remote_by_uid: dict[str, Memo],
        local_by_uid: dict[str, tuple[Path, MemoDocument]],
        untracked_local: list[tuple[Path, MemoDocument]],
        report: SyncReport,
        space: str | None = None,
    ) -> set[str]:
        pushed_uids: set[str] = set()
        for uid, (file_path, doc) in local_by_uid.items():
            if uid not in remote_by_uid:
                created = await self.client.create_memo(
                    content=doc.content,
                    visibility=doc.visibility,
                    space=doc.space or space or None,
                )
                self._write_memo_to_path(created, file_path)
                if created.uid:
                    remote_by_uid[created.uid] = created
                    pushed_uids.add(created.uid)
                report.created_remote += 1
                continue

            memo = remote_by_uid[uid]
            record = self.store.get_by_uid(uid) or self.store.get_by_path(file_path)
            if record is None:
                continue

            local_hash = content_hash(doc.content)
            remote_hash = content_hash(memo.content)
            local_changed = local_hash != record.last_content_hash
            remote_changed = remote_hash != record.last_content_hash

            if local_changed and not remote_changed:
                updated = await self.client.update_memo(
                    memo.name,
                    content=doc.content,
                    visibility=doc.visibility,
                )
                self._write_memo_to_path(updated, file_path)
                remote_by_uid[uid] = updated
                pushed_uids.add(uid)
                report.pushed += 1

        for file_path, doc in untracked_local:
            if not doc.content.strip():
                continue
            created = await self.client.create_memo(
                content=doc.content,
                visibility=doc.visibility,
                space=doc.space or space or None,
            )
            self._write_memo_to_path(created, file_path)
            if created.uid:
                remote_by_uid[created.uid] = created
                pushed_uids.add(created.uid)
            report.created_remote += 1
        return pushed_uids

    async def sync_once(self, space: str | None = None) -> SyncReport:
        async with self._lock:
            report = SyncReport()
            remote_memos = await self.client.list_all_memos(space=space or None)
            remote_by_uid = {m.uid: m for m in remote_memos if m.uid}
            local_by_uid, untracked_local = self._collect_local_state()

            pushed_uids = await self.push_local_changes(
                remote_by_uid, local_by_uid, untracked_local, report, space=space
            )
            local_by_uid, _ = self._collect_local_state()
            await self.pull_remote_changes(
                remote_by_uid, local_by_uid, report, skip_uids=pushed_uids
            )

            self.last_report = report
            return report

    async def resolve_conflict(
        self,
        memo_uid: str,
        strategy: Literal["keep_local", "keep_remote", "keep_both"],
    ) -> SyncRecord:
        """Resolve an active conflict by uid using the chosen strategy."""
        record = self.store.get_by_uid(memo_uid)
        if record is None:
            raise KeyError(f"Unknown memo uid: {memo_uid}")

        file_path = Path(record.file_path)
        conflict_path = Path(record.conflict_path) if record.conflict_path else None

        local_text = record.local_content
        if not local_text and conflict_path and conflict_path.exists():
            local_text = parse_markdown_file(
                conflict_path.read_text(encoding="utf-8")
            ).content

        remote_text = record.remote_content
        if not remote_text and file_path.exists():
            remote_text = parse_markdown_file(
                file_path.read_text(encoding="utf-8")
            ).content

        if strategy == "keep_local":
            updated = await self.client.update_memo(
                record.memo_name,
                content=local_text,
            )
            if conflict_path and conflict_path.exists():
                conflict_path.unlink()
            return self._write_memo_to_path(updated, file_path, status="synced")

        if strategy == "keep_remote":
            remote_memo = Memo(
                name=record.memo_name,
                content=remote_text,
                updateTime=record.remote_updated_at or record.last_memo_update,
            )
            if conflict_path and conflict_path.exists():
                conflict_path.unlink()
            return self._write_memo_to_path(remote_memo, file_path, status="synced")

        # keep_both: create a separate memo/file from the local conflict copy and clear conflict
        created = await self.client.create_memo(content=local_text)
        if conflict_path and conflict_path.exists():
            new_path = file_path.with_name(f"{file_path.stem}-{created.uid}.md")
            self._write_memo_to_path(created, new_path, status="synced")
            conflict_path.unlink()

        remote_memo = Memo(
            name=record.memo_name,
            content=remote_text,
            updateTime=record.remote_updated_at or record.last_memo_update,
        )
        return self._write_memo_to_path(remote_memo, file_path, status="synced")


class _MarkdownChangeHandler(FileSystemEventHandler):
    def __init__(self, vault_dir: Path, on_change: Callable[[], None]) -> None:
        self.vault_dir = vault_dir
        self.on_change = on_change

    def on_any_event(self, event: FileSystemEvent) -> None:
        if event.is_directory:
            return
        src_path = Path(str(event.src_path))
        if src_path.suffix.lower() != ".md":
            return
        try:
            if _is_ignored_path(src_path.resolve(), self.vault_dir):
                return
        except ValueError:
            return
        self.on_change()


class VaultWatcher:
    """Watches `vault_dir` for `.md` changes and schedules sync runs."""

    def __init__(self, engine: SyncEngine, loop: asyncio.AbstractEventLoop) -> None:
        self.engine = engine
        self.loop = loop
        self._observer: Observer | None = None
        self._pending: asyncio.TimerHandle | None = None

    def _schedule_sync(self) -> None:
        def _trigger() -> None:
            if self._pending is not None:
                self._pending.cancel()
            self._pending = self.loop.call_later(
                1.0, lambda: asyncio.create_task(self.engine.sync_once())
            )

        self.loop.call_soon_threadsafe(_trigger)

    def start(self) -> None:
        handler = _MarkdownChangeHandler(self.engine.vault_dir, self._schedule_sync)
        observer = Observer()
        observer.schedule(handler, str(self.engine.vault_dir), recursive=True)
        observer.start()
        self._observer = observer

    def stop(self) -> None:
        if self._observer is not None:
            self._observer.stop()
            self._observer.join(timeout=3.0)
            self._observer = None
