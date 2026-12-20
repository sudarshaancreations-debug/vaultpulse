"""Offline tests for bidirectional Markdown <-> Memos sync and `.conflict.md` handling."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from memos_pulse.client import Memo, extract_tags
from memos_pulse.config import SyncConfig
from memos_pulse.sync.engine import SyncEngine
from memos_pulse.sync.frontmatter import parse_markdown_file


class FakeMemosClient:
    """In-memory Memos API double for offline sync tests."""

    def __init__(self, initial: list[Memo] | None = None) -> None:
        self.base_url = "http://127.0.0.1:5230"
        self.memos: dict[str, Memo] = {m.uid: m for m in (initial or [])}
        self._counter = 1

    async def list_all_memos(self, space: str | None = None) -> list[Memo]:
        items = list(self.memos.values())
        if space:
            items = [m for m in items if m.space == space]
        return items

    async def create_memo(
        self,
        content: str,
        visibility: str = "PRIVATE",
        parent: str | None = None,
        space: str | None = None,
    ) -> Memo:
        uid = f"new{self._counter}"
        self._counter += 1
        now = datetime.now(UTC).isoformat()
        memo = Memo(
            name=f"memos/{uid}",
            content=content,
            visibility=visibility,
            parent=parent,
            space=space or "",
            tags=extract_tags(content),
            createTime=now,
            updateTime=now,
        )
        self.memos[uid] = memo
        return memo

    async def update_memo(
        self, memo_name: str, content: str, visibility: str | None = None
    ) -> Memo:
        uid = memo_name.rsplit("/", 1)[-1]
        existing = self.memos[uid]
        now = datetime.now(UTC).isoformat()
        updated = existing.model_copy(
            update={
                "content": content,
                "visibility": visibility or existing.visibility,
                "tags": extract_tags(content),
                "update_time": now,
            }
        )
        self.memos[uid] = updated
        return updated


@pytest.mark.asyncio
async def test_bidirectional_sync_pull_push_and_no_duplicates(tmp_path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    db_path = tmp_path / "pulse.db"

    now = datetime.now(UTC).isoformat()
    remote_memo = Memo(
        name="memos/m1",
        content="Remote note #work",
        visibility="PRIVATE",
        space="spaces/eng",
        tags=["work"],
        createTime=now,
        updateTime=now,
    )
    fake_client = FakeMemosClient([remote_memo])
    cfg = SyncConfig(vault_dir=str(vault), db_path=str(db_path))
    engine = SyncEngine(client=fake_client, config=cfg)  # type: ignore[arg-type]

    r1 = await engine.sync_once()
    assert r1.created_local == 1
    pulled_file = vault / "m1.md"
    assert pulled_file.exists()
    doc = parse_markdown_file(pulled_file.read_text(encoding="utf-8"))
    assert doc.uid == "m1"
    assert doc.memo_name == "memos/m1"
    assert "Remote note #work" in doc.content

    local_note = vault / "daily-idea.md"
    local_note.write_text("Build an offline sync engine #ideas\n", encoding="utf-8")

    r2 = await engine.sync_once()
    assert r2.created_remote == 1
    assert r2.unchanged == 1
    assert "new1" in fake_client.memos

    updated_local_doc = parse_markdown_file(local_note.read_text(encoding="utf-8"))
    assert updated_local_doc.uid == "new1"

    r3 = await engine.sync_once()
    assert r3.created_local == 0
    assert r3.created_remote == 0
    assert r3.unchanged == 2


@pytest.mark.asyncio
async def test_sync_conflict_preserves_both_versions_with_conflict_file(tmp_path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    db_path = tmp_path / "pulse.db"

    t0 = datetime.now(UTC) - timedelta(minutes=10)
    remote = Memo(
        name="memos/c1",
        content="Original content",
        visibility="PRIVATE",
        createTime=t0.isoformat(),
        updateTime=t0.isoformat(),
    )
    fake_client = FakeMemosClient([remote])
    cfg = SyncConfig(vault_dir=str(vault), db_path=str(db_path))
    engine = SyncEngine(client=fake_client, config=cfg)  # type: ignore[arg-type]
    await engine.sync_once()

    local_file = vault / "c1.md"
    local_file.write_text(
        "---\nmemo_name: memos/c1\nuid: c1\nvisibility: PRIVATE\n---\n\nLocal edit\n",
        encoding="utf-8",
    )

    t1 = datetime.now(UTC)
    fake_client.memos["c1"] = remote.model_copy(
        update={"content": "Remote edit", "update_time": t1.isoformat()}
    )

    report = await engine.sync_once()
    assert report.conflicts_detected == 1
    assert report.pulled == 1
    assert "Remote edit" in local_file.read_text(encoding="utf-8")

    conflict_copy = vault / "c1.conflict.md"
    assert conflict_copy.exists()
    assert "Local edit" in conflict_copy.read_text(encoding="utf-8")

    rec = engine.store.get_by_uid("c1")
    assert rec is not None
    assert rec.status == "conflict"
