"""YAML frontmatter mapping between local Markdown files and Memos resources."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import yaml

from memos_pulse.client import Memo, extract_tags


@dataclass
class MemoDocument:
    """In-memory representation of a synced Markdown note."""

    content: str
    uid: str = ""
    memo_name: str = ""
    tags: list[str] = field(default_factory=list)
    space: str = ""
    visibility: str = "PRIVATE"
    updated_at: str = ""
    synced_at: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_memo(cls, memo: Memo, synced_at: str | None = None) -> MemoDocument:
        return cls(
            content=memo.content,
            uid=memo.uid,
            memo_name=memo.name,
            tags=memo.resolved_tags,
            space=memo.space,
            visibility=memo.visibility or "PRIVATE",
            updated_at=memo.update_time or memo.create_time,
            synced_at=synced_at or datetime.now(UTC).isoformat(),
        )


def content_hash(content: str) -> str:
    """Stable SHA-256 hash of normalized markdown body content."""
    normalized = (content or "").replace("\r\n", "\n").strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def parse_markdown_file(raw: str) -> MemoDocument:
    """Parse YAML frontmatter and markdown body from a `.md` file."""
    text = raw.replace("\r\n", "\n")
    if text.startswith("---\n"):
        end_idx = text.find("\n---\n", 4)
        if end_idx == -1 and text.endswith("\n---"):
            end_idx = len(text) - 4
        if end_idx != -1:
            fm_raw = text[4:end_idx]
            body = text[end_idx + 5 :] if len(text) > end_idx + 5 else ""
            meta = yaml.safe_load(fm_raw) or {}
            if not isinstance(meta, dict):
                meta = {}
            memo_name = str(meta.pop("memo_name", "") or "")
            uid = str(meta.pop("uid", "") or meta.pop("memo_uid", "") or "")
            if not uid and memo_name:
                uid = memo_name.rsplit("/", 1)[-1]
            if not memo_name and uid:
                memo_name = f"memos/{uid}"

            tags = meta.pop("tags", None)
            if tags is None:
                tags = extract_tags(body)
            elif isinstance(tags, str):
                tags = [t.strip().lstrip("#") for t in tags.split(",") if t.strip()]
            else:
                tags = [str(t).lstrip("#") for t in tags]

            space = str(meta.pop("space", "") or "")
            visibility = str(meta.pop("visibility", "PRIVATE") or "PRIVATE")
            updated_at = str(meta.pop("updated_at", "") or "")
            synced_at = str(meta.pop("synced_at", "") or "")
            return MemoDocument(
                content=body.strip("\n"),
                uid=uid,
                memo_name=memo_name,
                tags=tags,
                space=space,
                visibility=visibility,
                updated_at=updated_at,
                synced_at=synced_at,
                extra=meta,
            )

    body = text.strip("\n")
    return MemoDocument(content=body, tags=extract_tags(body))


def render_markdown_file(doc: MemoDocument) -> str:
    """Serialize a `MemoDocument` to Markdown with YAML frontmatter."""
    frontmatter: dict[str, Any] = {}
    if doc.memo_name:
        frontmatter["memo_name"] = doc.memo_name
    elif doc.uid:
        frontmatter["memo_name"] = f"memos/{doc.uid}"
    if doc.uid:
        frontmatter["uid"] = doc.uid
    if doc.space:
        frontmatter["space"] = doc.space
    frontmatter["visibility"] = doc.visibility or "PRIVATE"
    if doc.tags:
        frontmatter["tags"] = doc.tags
    if doc.updated_at:
        frontmatter["updated_at"] = doc.updated_at
    if doc.synced_at:
        frontmatter["synced_at"] = doc.synced_at
    for key, value in doc.extra.items():
        if key not in frontmatter:
            frontmatter[key] = value

    dumped = yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True).strip()
    body = doc.content.strip("\n")
    return f"---\n{dumped}\n---\n\n{body}\n"
