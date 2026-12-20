"""Offline tests for attachment/media link sync into `<vault>/assets/`."""

from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest
import respx

from memos_pulse.client import MemosClient
from memos_pulse.config import SyncConfig
from memos_pulse.sync.engine import SyncEngine
from memos_pulse.sync.frontmatter import parse_markdown_file


@respx.mock
@pytest.mark.asyncio
async def test_pull_localizes_memos_attachments_to_assets_dir(tmp_path) -> None:
    vault = tmp_path / "vault"
    db_path = tmp_path / "pulse.db"
    now = datetime.now(UTC).isoformat()

    respx.get("http://127.0.0.1:5230/api/memos").mock(
        return_value=httpx.Response(
            200,
            json={
                "memos": [
                    {
                        "name": "memos/att1",
                        "content": "Diagram:\n![arch](/file/resources/r99/diagram.png)",
                        "visibility": "PRIVATE",
                        "createTime": now,
                        "updateTime": now,
                    }
                ],
                "nextPageToken": "",
            },
        )
    )
    img_route = respx.get("http://127.0.0.1:5230/file/resources/r99/diagram.png").mock(
        return_value=httpx.Response(200, content=b"\x89PNG\r\n\x1a\nFAKEPNG")
    )

    client = MemosClient("http://127.0.0.1:5230", "memos_pat_test")
    engine = SyncEngine(
        client=client,
        config=SyncConfig(vault_dir=str(vault), db_path=str(db_path)),
    )

    report = await engine.sync_once()
    assert report.created_local == 1
    assert report.attachments_synced == 1
    assert img_route.called

    asset_file = vault / "assets" / "diagram.png"
    assert asset_file.exists()
    assert asset_file.read_bytes() == b"\x89PNG\r\n\x1a\nFAKEPNG"

    note = parse_markdown_file((vault / "att1.md").read_text(encoding="utf-8"))
    assert "![arch](assets/diagram.png)" in note.content
