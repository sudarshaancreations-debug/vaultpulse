"""Offline tests for tag-driven automation rules (`url_clipper`, `todo_export`)."""

from __future__ import annotations

import json

import httpx
import pytest
import respx

from memos_pulse.client import Memo, MemosClient
from memos_pulse.rules.todo_export import TodoExportRule
from memos_pulse.rules.url_clipper import UrlClipperRule


class FakeCompleter:
    async def complete(self, system_prompt: str, user_prompt: str) -> str:
        return "- Bullet one\n- Bullet two"


@respx.mock
@pytest.mark.asyncio
async def test_url_clipper_rule_posts_comment_memo(pulse_config) -> None:
    respx.get("https://example.com/post").mock(
        return_value=httpx.Response(
            200,
            text="<html><head><title>Example Post</title></head><body><p>Body text.</p></body></html>",
        )
    )
    comment_route = respx.post("http://127.0.0.1:5230/api/memos").mock(
        return_value=httpx.Response(
            200,
            json={
                "name": "memos/comment42",
                "content": "summary",
                "parent": "memos/clip1",
                "visibility": "PRIVATE",
            },
        )
    )

    client = MemosClient(pulse_config.memos.base_url, pulse_config.memos.access_token)
    rule = UrlClipperRule(
        memos_client=client,
        rule_config=pulse_config.rules.url_clipper,
        llm_config=pulse_config.llm,
        completer=FakeCompleter(),
    )
    memo = Memo(
        name="memos/clip1",
        content="Read this https://example.com/post #clip",
        visibility="PRIVATE",
    )

    result = await rule.run(memo)
    assert result is not None
    assert result["status"] == "ok"
    assert result["title"] == "Example Post"
    assert result["comment_uid"] == "comment42"
    assert comment_route.called


@pytest.mark.asyncio
async def test_todo_export_rule_writes_json_and_markdown(pulse_config, tmp_path) -> None:
    rule = TodoExportRule(pulse_config.rules.todo_export)
    memo = Memo(
        name="memos/t1",
        content="Work list #todo\n- [ ] Write docs\n- [x] Setup repo\n- [ ] Add tests",
    )

    result = await rule.run(memo)
    assert result is not None
    assert result["status"] == "ok"
    assert result["exported_count"] == 2

    json_items = json.loads((tmp_path / "todos.json").read_text(encoding="utf-8"))
    assert [i["text"] for i in json_items] == ["Write docs", "Add tests"]

    md_text = (tmp_path / "todos.md").read_text(encoding="utf-8")
    assert "- [ ] Write docs" in md_text
    assert "- [ ] Add tests" in md_text
