"""Daily & weekly LLM digest generator with deterministic offline fallback."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Protocol

from openai import AsyncOpenAI

from memos_pulse.client import Memo, MemosClient
from memos_pulse.config import DigestConfig, LLMConfig
from memos_pulse.sync.state import SyncStateStore


class LLMCompleter(Protocol):
    """Protocol for an async text completion backend (mockable in tests)."""

    async def complete(self, system_prompt: str, user_prompt: str) -> str: ...


class OpenAICompatibleCompleter:
    """OpenAI-compatible LLM client (works with Ollama, Gemini, OpenAI)."""

    def __init__(self, config: LLMConfig) -> None:
        self.config = config
        self._client = AsyncOpenAI(
            base_url=config.base_url,
            api_key=config.api_key or "ollama",
        )
        self._fallback = FallbackCompleter()

    async def complete(self, system_prompt: str, user_prompt: str) -> str:
        try:
            response = await self._client.chat.completions.create(
                model=self.config.model,
                temperature=self.config.temperature,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
            )
            return (response.choices[0].message.content or "").strip()
        except Exception:
            return await self._fallback.complete(system_prompt, user_prompt)


class FallbackCompleter:
    """Deterministic offline summarizer used when no LLM endpoint is configured."""

    async def complete(self, system_prompt: str, user_prompt: str) -> str:
        bullets: list[str] = []
        for line in user_prompt.splitlines():
            stripped = line.strip()
            if (
                stripped.startswith("- [")
                or stripped.startswith("### ")
                or stripped.startswith("#### ")
                or stripped.startswith("Title:")
                or stripped.startswith("URL:")
            ):
                bullets.append(f"- {stripped}" if not stripped.startswith("-") else stripped)
        if not bullets:
            snippet = " ".join(user_prompt.split())[:200]
            return f"- {snippet}" if snippet else "- No structured memo items found."
        return "\n".join(bullets)


def build_completer(config: LLMConfig) -> LLMCompleter:
    if config.provider.lower() == "fallback" or not config.base_url or not config.api_key:
        return FallbackCompleter()
    return OpenAICompatibleCompleter(config)


def filter_memos_by_window(
    memos: list[Memo],
    days: int = 1,
    digest_tag: str = "#digest",
    now: datetime | None = None,
) -> list[Memo]:
    """Return non-digest memos updated/created within the last `days` days."""
    reference = now or datetime.now(UTC)
    cutoff = reference - timedelta(days=days)
    normalized_tag = digest_tag.lstrip("#").lower()

    selected: list[Memo] = []
    for memo in memos:
        if memo.state and memo.state != "NORMAL":
            continue
        tags_lower = {t.lower() for t in memo.resolved_tags}
        if normalized_tag and normalized_tag in tags_lower:
            continue
        if memo.updated_at >= cutoff:
            selected.append(memo)
    return selected


def cluster_memos(memos: list[Memo]) -> dict[str, dict[str, list[Memo]]]:
    """Group memos by Space -> primary #tag."""
    clusters: dict[str, dict[str, list[Memo]]] = defaultdict(lambda: defaultdict(list))
    for memo in memos:
        space_key = memo.space or "personal"
        tags = memo.resolved_tags
        tag_key = f"#{tags[0]}" if tags else "untagged"
        clusters[space_key][tag_key].append(memo)
    return {space: dict(tag_map) for space, tag_map in clusters.items()}


def build_digest_prompt(
    clusters: dict[str, dict[str, list[Memo]]],
    base_url: str,
) -> str:
    """Render clustered memos into a structured prompt with source links."""
    lines: list[str] = []
    clean_base = base_url.rstrip("/")
    for space, tag_map in sorted(clusters.items()):
        lines.append(f"### Space: {space}")
        for tag, items in sorted(tag_map.items()):
            lines.append(f"#### Tag: {tag}")
            for memo in items:
                memo_link = f"{clean_base}/m/{memo.uid}" if memo.uid else clean_base
                snippet = " ".join(memo.content.strip().split())
                lines.append(f"- [{memo.uid or 'memo'}]({memo_link}): {snippet}")
    return "\n".join(lines)


class DigestGenerator:
    """Generates and optionally posts daily/weekly clustered memo digests."""

    def __init__(
        self,
        memos_client: MemosClient,
        llm_config: LLMConfig,
        digest_config: DigestConfig,
        completer: LLMCompleter | None = None,
        store: SyncStateStore | None = None,
    ) -> None:
        self.memos_client = memos_client
        self.llm_config = llm_config
        self.digest_config = digest_config
        self.completer = completer or build_completer(llm_config)
        self.store = store

    async def generate(
        self,
        days: int = 1,
        space: str | None = None,
        dry_run: bool = False,
        now: datetime | None = None,
    ) -> dict:
        all_memos = await self.memos_client.list_all_memos(space=space or None)
        recent = filter_memos_by_window(
            all_memos,
            days=days,
            digest_tag=self.digest_config.digest_tag,
            now=now,
        )
        if not recent:
            return {
                "memo_count": 0,
                "space_count": 0,
                "posted": False,
                "content": "",
                "created_memo": None,
            }

        clusters = cluster_memos(recent)
        prompt_body = build_digest_prompt(clusters, self.memos_client.base_url)

        period_label = "Daily" if days <= 1 else f"{days}-Day"
        system_prompt = (
            "You are a concise personal knowledge assistant. Summarize the user's memos "
            "grouped by Space and #tag. Preserve markdown links `[uid](url)` to key source "
            "memos, highlight decisions, and list open action items."
        )
        user_prompt = (
            f"Create a {period_label} Digest from these {len(recent)} memos:\n\n{prompt_body}"
        )

        summary = await self.completer.complete(system_prompt, user_prompt)
        reference = (now or datetime.now(UTC)).strftime("%Y-%m-%d")
        digest_tag = self.digest_config.digest_tag
        if digest_tag and not digest_tag.startswith("#"):
            digest_tag = f"#{digest_tag}"

        final_content = (
            f"## {period_label} Digest ({reference})\n\n"
            f"{summary}\n\n"
            f"---\n"
            f"*Summarized {len(recent)} memos across {len(clusters)} space(s).* {digest_tag}"
        ).strip()

        created_memo: Memo | None = None
        posted = False
        if not dry_run and self.digest_config.post_back:
            created_memo = await self.memos_client.create_memo(
                content=final_content,
                visibility=self.digest_config.visibility,
                space=space or None,
            )
            posted = True

        if self.store is not None:
            self.store.record_digest_run(
                days=days,
                memo_count=len(recent),
                posted=posted,
                content=final_content,
                created_uid=created_memo.uid if created_memo else "",
            )

        return {
            "memo_count": len(recent),
            "space_count": len(clusters),
            "posted": posted,
            "content": final_content,
            "created_memo": created_memo,
        }
