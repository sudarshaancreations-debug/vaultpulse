"""Offline tests for side-by-side conflict diff & keep_local/keep_remote/keep_both resolution."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from memos_pulse.client import Memo, extract_tags
from memos_pulse.main import create_app
from memos_pulse.sync.frontmatter import parse_markdown_file


class FakeConflictClient:
    def __init__(self, initial: list[Memo]) -> None:
        self.base_url = "http://127.0.0.1:5230"
        self.memos: dict[str, Memo] = {m.uid: m for m in initial}
        self._counter = 1

    async def list_all_memos(self, space: str | None = None) -> list[Memo]:
        return list(self.memos.values())

    async def create_memo(
        self,
        content: str,
        visibility: str = "PRIVATE",
        parent: str | None = None,
        space: str | None = None,
    ) -> Memo:
        uid = f"both{self._counter}"
        self._counter += 1
        now = datetime.now(UTC).isoformat()
        memo = Memo(
            name=f"memos/{uid}",
            content=content,
            visibility=visibility,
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
                "tags": extract_tags(content),
                "update_time": now,
            }
        )
        self.memos[uid] = updated
        return updated


@pytest.mark.asyncio
async def test_conflict_resolution_keep_local_remote_and_both(pulse_config, tmp_path) -> None:
    t0 = datetime.now(UTC) - timedelta(minutes=10)
    m1 = Memo(
        name="memos/cf1",
        content="Initial 1",
        createTime=t0.isoformat(),
        updateTime=t0.isoformat(),
    )
    m2 = Memo(
        name="memos/cf2",
        content="Initial 2",
        createTime=t0.isoformat(),
        updateTime=t0.isoformat(),
    )
    m3 = Memo(
        name="memos/cf3",
        content="Initial 3",
        createTime=t0.isoformat(),
        updateTime=t0.isoformat(),
    )
    fake_client = FakeConflictClient([m1, m2, m3])
    app = create_app(pulse_config, memos_client=fake_client, enable_background=False)  # type: ignore[arg-type]
    engine = app.state.sync_engine

    await engine.sync_once()

    vault = pulse_config.sync.resolved_vault_dir
    for uid, label in [("cf1", "Local 1"), ("cf2", "Local 2"), ("cf3", "Local 3")]:
        f = vault / f"{uid}.md"
        f.write_text(
            f"---\nmemo_name: memos/{uid}\nuid: {uid}\nvisibility: PRIVATE\n---\n\n{label}\n",
            encoding="utf-8",
        )
        t1 = datetime.now(UTC)
        fake_client.memos[uid] = fake_client.memos[uid].model_copy(
            update={"content": f"Remote {uid}", "update_time": t1.isoformat()}
        )

    report = await engine.sync_once()
    assert report.conflicts_detected == 3

    with TestClient(app) as client:
        listed = client.get("/api/sync/conflicts").json()["conflicts"]
        assert len(listed) == 3

        # 1. keep_local
        r_local = client.post(
            "/api/sync/conflicts/cf1/resolve",
            json={"strategy": "keep_local"},
        )
        assert r_local.status_code == 200
        assert fake_client.memos["cf1"].content == "Local 1"
        assert not (vault / "cf1.conflict.md").exists()

        # 2. keep_remote
        r_remote = client.post(
            "/api/sync/conflicts/cf2/resolve",
            json={"strategy": "keep_remote"},
        )
        assert r_remote.status_code == 200
        assert "Remote cf2" in parse_markdown_file((vault / "cf2.md").read_text()).content
        assert not (vault / "cf2.conflict.md").exists()

        # 3. keep_both
        r_both = client.post(
            "/api/sync/conflicts/cf3/resolve",
            json={"strategy": "keep_both"},
        )
        assert r_both.status_code == 200
        assert "both1" in fake_client.memos
        assert fake_client.memos["both1"].content == "Local 3"
        assert (vault / "cf3-both1.md").exists()

        remaining = client.get("/api/sync/conflicts").json()["conflicts"]
        assert remaining == []
