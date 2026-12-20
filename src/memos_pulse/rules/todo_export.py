"""Extract `- [ ]` tasks from `#todo` memos to local JSON and Markdown files."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from memos_pulse.client import Memo
from memos_pulse.config import TodoExportConfig
from memos_pulse.rules.base import BaseRule

_TASK_RE = re.compile(r"^\s*[-*]\s+\[( |x|X)\]\s+(.+?)\s*$", re.MULTILINE)


def extract_tasks(content: str) -> list[dict[str, Any]]:
    """Extract markdown checklist items from memo content."""
    tasks: list[dict[str, Any]] = []
    for match in _TASK_RE.finditer(content or ""):
        done = match.group(1).lower() == "x"
        text = match.group(2).strip()
        if text:
            tasks.append({"text": text, "done": done})
    return tasks


class TodoExportRule(BaseRule):
    """Exports open checklist items from `#todo` memos to `todos.json` and `todos.md`."""

    name = "todo_export"
    description = "Extracts - [ ] tasks from #todo memos to local todos.json and todos.md."

    def __init__(self, config: TodoExportConfig) -> None:
        self.config = config
        self.trigger_tag = config.trigger_tag

    def matches(self, memo: Memo) -> bool:
        if not self.config.enabled:
            return False
        trigger = self.config.trigger_tag.lstrip("#").lower()
        return trigger in {t.lower() for t in memo.resolved_tags}

    def _write_exports(self, memo: Memo, open_tasks: list[dict[str, Any]]) -> tuple[Path, Path]:
        json_path = Path(self.config.json_export_path).expanduser()
        json_path.parent.mkdir(parents=True, exist_ok=True)
        existing: list[dict[str, Any]] = []
        if json_path.exists():
            try:
                existing = json.loads(json_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                existing = []

        seen = {(item.get("memo_uid"), item.get("text")) for item in existing}
        added: list[dict[str, Any]] = []
        for task in open_tasks:
            key = (memo.uid, task["text"])
            if key not in seen:
                entry = {
                    "memo_uid": memo.uid,
                    "memo_name": memo.name,
                    "text": task["text"],
                    "done": False,
                }
                existing.append(entry)
                added.append(entry)
                seen.add(key)

        json_path.write_text(json.dumps(existing, indent=2), encoding="utf-8")

        md_path = Path(self.config.markdown_export_path).expanduser()
        md_path.parent.mkdir(parents=True, exist_ok=True)
        if not md_path.exists():
            md_path.write_text("# Exported Memos Tasks\n\n", encoding="utf-8")
        if added:
            lines = [f"- [ ] {item['text']} *(from `{item['memo_uid']}`)*" for item in added]
            with md_path.open("a", encoding="utf-8") as handle:
                handle.write("\n".join(lines) + "\n")

        return json_path, md_path

    async def run(self, memo: Memo) -> dict[str, Any] | None:
        if not self.matches(memo):
            return None

        tasks = extract_tasks(memo.content)
        open_tasks = [t for t in tasks if not t["done"]]
        if not open_tasks:
            return {"rule": self.name, "status": "skipped", "reason": "no_open_tasks"}

        json_path, md_path = self._write_exports(memo, open_tasks)
        return {
            "rule": self.name,
            "status": "ok",
            "exported_count": len(open_tasks),
            "json_path": str(json_path),
            "markdown_path": str(md_path),
        }
