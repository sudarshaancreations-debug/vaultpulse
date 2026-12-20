"""Offline tests for the Memos `/api/` REST client."""

from __future__ import annotations

import httpx
import pytest
import respx

from memos_pulse.client import MemosClient


@respx.mock
@pytest.mark.asyncio
async def test_client_list_pagination_and_bearer_auth() -> None:
    route_1 = respx.get("http://127.0.0.1:5230/api/memos").mock(
        side_effect=[
            httpx.Response(
                200,
                json={
                    "memos": [
                        {
                            "name": "memos/a1",
                            "content": "First memo #dev",
                            "visibility": "PRIVATE",
                        }
                    ],
                    "nextPageToken": "page2",
                },
            ),
            httpx.Response(
                200,
                json={
                    "memos": [
                        {
                            "name": "memos/a2",
                            "content": "Second memo #ops",
                            "visibility": "PUBLIC",
                        }
                    ],
                    "nextPageToken": "",
                },
            ),
        ]
    )

    client = MemosClient("http://127.0.0.1:5230", "memos_pat_secret")
    memos = await client.list_all_memos()

    assert len(memos) == 2
    assert [m.uid for m in memos] == ["a1", "a2"]
    assert route_1.call_count == 2
    req = route_1.calls[0].request
    assert req.headers["Authorization"] == "Bearer memos_pat_secret"
    assert req.url.params["filter"] == "parent == null"


@respx.mock
@pytest.mark.asyncio
async def test_client_create_comment_and_update() -> None:
    create_route = respx.post("http://127.0.0.1:5230/api/memos").mock(
        return_value=httpx.Response(
            200,
            json={
                "name": "memos/c99",
                "content": "Summary comment",
                "parent": "memos/a1",
                "visibility": "PRIVATE",
            },
        )
    )
    patch_route = respx.patch("http://127.0.0.1:5230/api/memos/a1").mock(
        return_value=httpx.Response(
            200,
            json={"name": "memos/a1", "content": "Updated body", "visibility": "PRIVATE"},
        )
    )

    client = MemosClient("http://127.0.0.1:5230", "memos_pat_secret")
    comment = await client.add_comment("memos/a1", "Summary comment")
    updated = await client.update_memo("memos/a1", "Updated body")

    assert comment.uid == "c99"
    assert comment.parent == "memos/a1"
    assert create_route.called
    assert patch_route.called
    assert updated.content == "Updated body"
