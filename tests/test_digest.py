"""Offline tests for clustered daily/weekly LLM digest generation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from memos_pulse.client import Memo
from memos_pulse.config import DigestConfig, LLMConfig
from memos_pulse.digest import DigestGenerator, cluster_memos, filter_memos_by_window


class RecordingCompleter:
    def __init__(self) -> None:
        self.prompts: list[tuple[str, str]] = []

    async def complete(self, system_prompt: str, user_prompt: str) -> str:
        self.prompts.append((system_prompt, user_prompt))
        return "### Highlights\n- Reviewed Memos 26.12 architecture [abc1](http://memos.local/m/abc1)"


class FakeDigestMemosClient:
    def __init__(self, memos: list[Memo]) -> None:
        self.base_url = "http://memos.local"
        self._memos = memos
        self.created: list[dict] = []

    async def list_all_memos(self, space: str | None = None) -> list[Memo]:
        return self._memos

    async def create_memo(
        self, content: str, visibility: str = "PRIVATE", space: str | None = None
    ) -> Memo:
        self.created.append(
            {"content": content, "visibility": visibility, "space": space}
        )
        return Memo(name="memos/digest99", content=content, visibility=visibility)


@pytest.mark.asyncio
async def test_digest_clustering_and_post_back() -> None:
    now = datetime(2026, 12, 20, 18, 0, tzinfo=UTC)
    recent_1 = Memo(
        name="memos/abc1",
        content="Shipped webhook verifier #dev",
        space="spaces/work",
        tags=["dev"],
        updateTime=(now - timedelta(hours=2)).isoformat(),
    )
    recent_2 = Memo(
        name="memos/abc2",
        content="Buy coffee beans #personal",
        space="",
        tags=["personal"],
        updateTime=(now - timedelta(hours=4)).isoformat(),
    )
    old_memo = Memo(
        name="memos/old1",
        content="Old note #dev",
        updateTime=(now - timedelta(days=5)).isoformat(),
    )
    previous_digest = Memo(
        name="memos/prev_d",
        content="## Daily Digest #digest",
        tags=["digest"],
        updateTime=(now - timedelta(hours=1)).isoformat(),
    )

    filtered = filter_memos_by_window(
        [recent_1, recent_2, old_memo, previous_digest],
        days=1,
        digest_tag="#digest",
        now=now,
    )
    assert [m.uid for m in filtered] == ["abc1", "abc2"]

    clusters = cluster_memos(filtered)
    assert "spaces/work" in clusters
    assert "#dev" in clusters["spaces/work"]
    assert "personal" in clusters

    client = FakeDigestMemosClient([recent_1, recent_2, old_memo, previous_digest])
    completer = RecordingCompleter()
    gen = DigestGenerator(
        memos_client=client,  # type: ignore[arg-type]
        llm_config=LLMConfig(),
        digest_config=DigestConfig(visibility="PRIVATE", post_back=True),
        completer=completer,
    )

    dry = await gen.generate(days=1, dry_run=True, now=now)
    assert dry["memo_count"] == 2
    assert dry["posted"] is False
    assert len(client.created) == 0
    assert "## Daily Digest (2026-12-20)" in dry["content"]
    assert "#digest" in dry["content"]

    live = await gen.generate(days=1, dry_run=False, now=now)
    assert live["posted"] is True
    assert live["created_memo"].uid == "digest99"
    assert len(client.created) == 1
