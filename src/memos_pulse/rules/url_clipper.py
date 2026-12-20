"""Auto-summarize URLs inside `#clip` memos and post a comment memo."""

from __future__ import annotations

import re
from typing import Any

import httpx
from bs4 import BeautifulSoup

from memos_pulse.client import Memo, MemosClient
from memos_pulse.config import LLMConfig, UrlClipperConfig
from memos_pulse.digest import LLMCompleter, build_completer
from memos_pulse.rules.base import BaseRule

_URL_RE = re.compile(r"https?://[^\s\)\]>\"']+")


def extract_urls(content: str) -> list[str]:
    """Extract unique HTTP/HTTPS URLs from memo content."""
    seen: set[str] = set()
    urls: list[str] = []
    for match in _URL_RE.findall(content or ""):
        cleaned = match.rstrip(".,;:!?")
        if cleaned not in seen:
            seen.add(cleaned)
            urls.append(cleaned)
    return urls


def extract_readable_text(html: str, max_chars: int = 4000) -> tuple[str, str]:
    """Extract (title, body_text) from raw HTML."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()
    title = soup.title.get_text(strip=True) if soup.title else ""
    text = " ".join(soup.get_text(separator=" ", strip=True).split())
    return title, text[:max_chars]


class UrlClipperRule(BaseRule):
    """Fetches URLs in `#clip` memos, summarizes them, and comments back via `parent`."""

    name = "url_clipper"
    description = "Summarizes URLs in #clip memos and posts a summary comment back to Memos."

    def __init__(
        self,
        memos_client: MemosClient,
        rule_config: UrlClipperConfig,
        llm_config: LLMConfig,
        completer: LLMCompleter | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.memos_client = memos_client
        self.config = rule_config
        self.trigger_tag = rule_config.trigger_tag
        self.completer = completer or build_completer(llm_config)
        self._http_client = http_client

    def matches(self, memo: Memo) -> bool:
        if not self.config.enabled:
            return False
        trigger = self.config.trigger_tag.lstrip("#").lower()
        return trigger in {t.lower() for t in memo.resolved_tags}

    async def _fetch_page(self, url: str) -> str:
        if self._http_client is not None:
            resp = await self._http_client.get(url, follow_redirects=True)
            resp.raise_for_status()
            return resp.text
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            return resp.text

    async def run(self, memo: Memo) -> dict[str, Any] | None:
        if not self.matches(memo):
            return None

        urls = extract_urls(memo.content)
        if not urls:
            return {"rule": self.name, "status": "skipped", "reason": "no_urls"}

        target_url = urls[0]
        html = await self._fetch_page(target_url)
        title, body = extract_readable_text(html, max_chars=self.config.max_chars)

        summary = await self.completer.complete(
            "Summarize the following web page into 3 concise bullet points.",
            f"URL: {target_url}\nTitle: {title}\n\nContent:\n{body}",
        )
        comment_body = f"**Clip Summary** ({title or target_url})\n\n{summary}"

        comment_memo: Memo | None = None
        if self.config.post_comment and memo.name:
            comment_memo = await self.memos_client.create_memo(
                content=comment_body,
                visibility=memo.visibility or "PRIVATE",
                parent=memo.name,
            )

        return {
            "rule": self.name,
            "status": "ok",
            "url": target_url,
            "title": title,
            "summary": summary,
            "comment_uid": comment_memo.uid if comment_memo else None,
        }
