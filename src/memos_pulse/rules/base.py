"""Rule interface, registry, and SQLite-backed custom tag rule runner."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

import httpx

from memos_pulse.client import Memo, MemosClient
from memos_pulse.sync.state import SyncStateStore


class BaseRule(ABC):
    """Base interface for tag-driven webhook automation rules."""

    name: str
    description: str
    trigger_tag: str

    @abstractmethod
    def matches(self, memo: Memo) -> bool:
        """Return True if this rule should execute for `memo`."""

    @abstractmethod
    async def run(self, memo: Memo) -> dict[str, Any] | None:
        """Execute the rule on `memo` and return structured outcome metadata."""


class RuleRegistry:
    """Registry for discovering, inspecting, and running tag-driven rules."""

    def __init__(self) -> None:
        self._rules: dict[str, BaseRule] = {}

    def register(self, rule: BaseRule) -> None:
        self._rules[rule.name] = rule

    def get(self, name: str) -> BaseRule | None:
        return self._rules.get(name)

    def list_rules(self) -> list[dict[str, str]]:
        return [
            {
                "name": rule.name,
                "description": rule.description,
                "trigger_tag": rule.trigger_tag,
            }
            for rule in self._rules.values()
        ]

    async def run_all(self, memo: Memo) -> list[dict[str, Any]]:
        outcomes: list[dict[str, Any]] = []
        for rule in self._rules.values():
            if rule.matches(memo):
                result = await rule.run(memo)
                if result is not None:
                    outcomes.append(result)
        return outcomes


class CustomRuleRunner:
    """Executes user-defined custom tag rules persisted in SQLite."""

    def __init__(
        self,
        store: SyncStateStore,
        registry: RuleRegistry,
        client: MemosClient,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.store = store
        self.registry = registry
        self.client = client
        self._http_client = http_client

    async def run_matching(self, memo: Memo) -> list[dict[str, Any]]:
        memo_tags = {t.lower() for t in memo.resolved_tags}
        outcomes: list[dict[str, Any]] = []
        for rule in self.store.list_custom_rules():
            if not rule["enabled"]:
                continue
            target_tag = str(rule["tag"]).lstrip("#").lower()
            if target_tag not in memo_tags:
                continue

            action = rule["action_type"]
            cfg = rule.get("config") or {}
            if action == "url_summary":
                clipper = self.registry.get("url_clipper")
                if clipper is not None:
                    res = await clipper.run(memo)
                    if res is not None:
                        outcomes.append(res)
            elif action == "todo_export":
                exporter = self.registry.get("todo_export")
                if exporter is not None:
                    res = await exporter.run(memo)
                    if res is not None:
                        outcomes.append(res)
            elif action == "append_tag":
                extra_tag = str(cfg.get("tag", "")).strip()
                if extra_tag and extra_tag not in memo.content:
                    new_content = f"{memo.content.rstrip()} {extra_tag}".strip()
                    if memo.name and memo.name != "memos/local-test":
                        await self.client.update_memo(memo.name, content=new_content)
                    outcomes.append(
                        {"rule": f"custom:{rule['id']}", "status": "ok", "appended_tag": extra_tag}
                    )
            elif action == "webhook_forward":
                target_url = str(cfg.get("url", "")).strip()
                if target_url:
                    payload = {"memo": memo.model_dump(by_alias=True), "rule_id": rule["id"]}
                    if self._http_client is not None:
                        resp = await self._http_client.post(target_url, json=payload)
                        resp.raise_for_status()
                    else:
                        async with httpx.AsyncClient(timeout=10.0) as client:
                            resp = await client.post(target_url, json=payload)
                            resp.raise_for_status()
                    outcomes.append(
                        {"rule": f"custom:{rule['id']}", "status": "ok", "forwarded_to": target_url}
                    )
        return outcomes
