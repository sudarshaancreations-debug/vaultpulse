"""Async Memos `/api/` REST client (v26.10+ / v26.12+) with Bearer PAT auth."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

import httpx
from pydantic import BaseModel, Field

_TAG_RE = re.compile(r"(?:^|\s)#([A-Za-z0-9_/-]+)")


def extract_tags(content: str) -> list[str]:
    """Extract unique #tags from memo markdown content, preserving order."""
    seen: set[str] = set()
    tags: list[str] = []
    for match in _TAG_RE.finditer(content or ""):
        tag = match.group(1)
        if tag not in seen:
            seen.add(tag)
            tags.append(tag)
    return tags


def parse_rfc3339(value: str | datetime | None) -> datetime:
    """Parse an RFC3339 timestamp string into a UTC-aware datetime."""
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    if not value:
        return datetime.now(UTC)
    normalized = value.replace("Z", "+00:00")
    dt = datetime.fromisoformat(normalized)
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


class Space(BaseModel):
    """Represents a Memos Space."""

    name: str
    display_name: str = Field(default="", alias="displayName")
    description: str = ""

    model_config = {"populate_by_name": True}


class Memo(BaseModel):
    """Represents a Memos `/api/memos` resource."""

    name: str = ""
    content: str = ""
    visibility: str = "PRIVATE"
    state: str = "NORMAL"
    pinned: bool = False
    parent: str | None = None
    space: str = ""
    tags: list[str] = Field(default_factory=list)
    attachments: list[dict[str, Any]] = Field(default_factory=list)
    create_time: str = Field(default="", alias="createTime")
    update_time: str = Field(default="", alias="updateTime")
    creator: str = ""

    model_config = {"populate_by_name": True}

    @property
    def uid(self) -> str:
        if "/" in self.name:
            return self.name.rsplit("/", 1)[-1]
        return self.name

    @property
    def resolved_tags(self) -> list[str]:
        if self.tags:
            return list(self.tags)
        return extract_tags(self.content)

    @property
    def updated_at(self) -> datetime:
        return parse_rfc3339(self.update_time or self.create_time)


class MemosClientError(RuntimeError):
    """Raised when the Memos `/api/` endpoint returns an HTTP error."""


class MemosClient:
    """Async wrapper over Memos 26.10+ `/api/` REST endpoints."""

    def __init__(
        self,
        base_url: str,
        access_token: str,
        timeout_seconds: float = 15.0,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.access_token = access_token
        self.timeout_seconds = timeout_seconds
        self._external_client = http_client

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"
        return headers

    def _client(self) -> httpx.AsyncClient:
        if self._external_client is not None:
            return self._external_client
        return httpx.AsyncClient(
            base_url=self.base_url,
            headers=self._headers(),
            timeout=self.timeout_seconds,
        )

    async def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        headers = kwargs.pop("headers", {})
        merged_headers = {**self._headers(), **headers}

        if self._external_client is not None:
            url = f"{self.base_url}{path}"
            resp = await self._external_client.request(
                method, url, headers=merged_headers, **kwargs
            )
        else:
            async with self._client() as client:
                resp = await client.request(method, path, headers=merged_headers, **kwargs)

        if resp.status_code >= 400:
            raise MemosClientError(
                f"Memos API {method} {path} failed ({resp.status_code}): {resp.text}"
            )
        if not resp.content:
            return {}
        return resp.json()

    async def list_memos(
        self,
        page_size: int = 100,
        page_token: str | None = None,
        filter_expr: str | None = "parent == null",
        space: str | None = None,
    ) -> tuple[list[Memo], str | None]:
        params: dict[str, Any] = {"pageSize": page_size}
        if page_token:
            params["pageToken"] = page_token
        if filter_expr:
            params["filter"] = filter_expr
        if space:
            params["parent"] = space

        data = await self._request("GET", "/api/memos", params=params)
        memos = [Memo.model_validate(item) for item in data.get("memos", [])]
        next_token = data.get("nextPageToken") or None
        return memos, next_token

    async def list_all_memos(
        self,
        page_size: int = 100,
        filter_expr: str | None = "parent == null",
        space: str | None = None,
    ) -> list[Memo]:
        all_memos: list[Memo] = []
        token: str | None = None
        while True:
            batch, token = await self.list_memos(
                page_size=page_size,
                page_token=token,
                filter_expr=filter_expr,
                space=space,
            )
            all_memos.extend(batch)
            if not token:
                break
        return all_memos

    async def get_memo(self, memo_name: str) -> Memo:
        normalized = memo_name if memo_name.startswith("memos/") else f"memos/{memo_name}"
        data = await self._request("GET", f"/api/{normalized}")
        return Memo.model_validate(data)

    async def create_memo(
        self,
        content: str,
        visibility: str = "PRIVATE",
        parent: str | None = None,
        space: str | None = None,
    ) -> Memo:
        payload: dict[str, Any] = {
            "content": content,
            "visibility": visibility,
        }
        if parent:
            payload["parent"] = parent
        if space:
            payload["space"] = space
        data = await self._request("POST", "/api/memos", json=payload)
        return Memo.model_validate(data)

    async def update_memo(
        self,
        memo_name: str,
        content: str,
        visibility: str | None = None,
        update_mask: str | list[str] = "content",
    ) -> Memo:
        normalized = memo_name if memo_name.startswith("memos/") else f"memos/{memo_name}"
        payload: dict[str, Any] = {"content": content}
        if isinstance(update_mask, str):
            mask = [part.strip() for part in update_mask.split(",") if part.strip()]
        else:
            mask = list(update_mask)

        if visibility is not None:
            payload["visibility"] = visibility
            if "visibility" not in mask:
                mask.append("visibility")

        params = {"updateMask": ",".join(mask)}
        data = await self._request(
            "PATCH", f"/api/{normalized}", params=params, json=payload
        )
        return Memo.model_validate(data)

    async def add_comment(
        self,
        memo_name: str,
        content: str,
        visibility: str = "PRIVATE",
    ) -> Memo:
        """Post a comment using the unified `/api/memos` endpoint with `parent` set."""
        normalized = memo_name if memo_name.startswith("memos/") else f"memos/{memo_name}"
        return await self.create_memo(
            content=content,
            visibility=visibility,
            parent=normalized,
        )

    async def list_spaces(self) -> list[Space]:
        data = await self._request("GET", "/api/spaces")
        return [Space.model_validate(item) for item in data.get("spaces", [])]

    async def download_attachment(self, url_path: str) -> bytes:
        """Download a Memos attachment/resource using Bearer PAT auth."""
        target = url_path if url_path.startswith("http") else f"{self.base_url}/{url_path.lstrip('/')}"
        headers = {}
        if self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"
        if self._external_client is not None:
            resp = await self._external_client.get(target, headers=headers)
        else:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                resp = await client.get(target, headers=headers)
        if resp.status_code >= 400:
            raise MemosClientError(
                f"Attachment download {target} failed ({resp.status_code})"
            )
        return resp.content

    async def health_check(self) -> bool:
        try:
            await self.list_memos(page_size=1)
            return True
        except Exception:
            return False
