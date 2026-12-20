"""Typer CLI for Memos Pulse (`serve`, `sync`, `digest`, `test-rule`)."""

from __future__ import annotations

import asyncio
from pathlib import Path

import typer
import uvicorn
from rich.console import Console
from rich.panel import Panel

from memos_pulse.client import Memo, MemosClient
from memos_pulse.config import load_config
from memos_pulse.digest import DigestGenerator
from memos_pulse.main import create_app
from memos_pulse.rules.base import RuleRegistry
from memos_pulse.rules.todo_export import TodoExportRule
from memos_pulse.rules.url_clipper import UrlClipperRule
from memos_pulse.sync.engine import SyncEngine

app = typer.Typer(
    name="vaultpulse",
    help="VaultPulse — companion automation, AI digests, and bidirectional Markdown sync for Memos.",
    no_args_is_help=True,
)
console = Console()


@app.command()
def serve(
    config: Path | None = typer.Option(
        None, "--config", "-c", help="Path to config.yaml"
    ),
    port: int | None = typer.Option(None, "--port", help="Bind port on 127.0.0.1"),
) -> None:
    """Start the FastAPI webhook server, scheduler, and live vault sync on 127.0.0.1."""
    cfg = load_config(config)
    bind_host = "127.0.0.1"
    bind_port = port or cfg.server.port
    console.print(
        f"[bold white]VaultPulse[/] listening on [cyan]http://{bind_host}:{bind_port}[/]"
    )
    fastapi_app = create_app(cfg)
    uvicorn.run(fastapi_app, host=bind_host, port=bind_port)


@app.command()
def sync(
    config: Path | None = typer.Option(
        None, "--config", "-c", help="Path to config.yaml"
    ),
    vault: Path | None = typer.Option(
        None, "--vault", "-v", help="Local Markdown/Obsidian vault directory"
    ),
    once: bool = typer.Option(
        True, "--once/--watch", help="Run a single sync pass (default) or watch continuously"
    ),
    space: str | None = typer.Option(
        None, "--space", "-s", help="Optional Memos Space resource name"
    ),
) -> None:
    """Run bidirectional sync between your local vault and Memos."""
    cfg = load_config(config)
    if vault is not None:
        cfg.sync.vault_dir = str(vault)
    client = MemosClient(
        base_url=cfg.memos.base_url,
        access_token=cfg.memos.access_token,
        timeout_seconds=cfg.memos.timeout_seconds,
    )
    engine = SyncEngine(client=client, config=cfg.sync)

    async def _run_sync() -> None:
        report = await engine.sync_once(space=space or cfg.memos.default_space or None)
        console.print(
            Panel.fit(
                f"Created local: [bold]{report.created_local}[/]\n"
                f"Created remote: [bold]{report.created_remote}[/]\n"
                f"Pulled updates: [bold]{report.pulled}[/]\n"
                f"Pushed updates: [bold]{report.pushed}[/]\n"
                f"Conflicts detected: [bold]{report.conflicts_detected}[/]\n"
                f"Unchanged: [bold]{report.unchanged}[/]",
                title="Sync Complete",
            )
        )
        if not once:
            console.print("Watching vault for changes (Ctrl+C to stop)...")
            while True:
                await asyncio.sleep(cfg.sync.poll_interval_seconds)
                await engine.sync_once(space=space or cfg.memos.default_space or None)

    asyncio.run(_run_sync())


@app.command()
def digest(
    config: Path | None = typer.Option(
        None, "--config", "-c", help="Path to config.yaml"
    ),
    days: int = typer.Option(1, "--days", "-d", help="Lookback window in days"),
    space: str | None = typer.Option(
        None, "--space", "-s", help="Optional Memos Space resource name"
    ),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Print digest without posting back to Memos"
    ),
) -> None:
    """Generate a daily or weekly LLM digest of recent memos."""
    cfg = load_config(config)
    client = MemosClient(
        base_url=cfg.memos.base_url,
        access_token=cfg.memos.access_token,
        timeout_seconds=cfg.memos.timeout_seconds,
    )
    generator = DigestGenerator(
        memos_client=client,
        llm_config=cfg.llm,
        digest_config=cfg.digest,
    )
    result = asyncio.run(
        generator.generate(
            days=days,
            space=space or cfg.memos.default_space or None,
            dry_run=dry_run,
        )
    )
    if result["memo_count"] == 0:
        console.print("[yellow]No matching memos found in the selected window.[/]")
        return
    console.print(Panel(result["content"], title=f"Digest ({result['memo_count']} memos)"))
    if result["posted"] and result["created_memo"]:
        console.print(f"Posted back to Memos as {result['created_memo'].name}")


@app.command("test-rule")
def test_rule(
    rule: str | None = typer.Option(
        None, "--rule", "-r", help="Rule name (`url_clipper` or `todo_export`)"
    ),
    sample_text: str = typer.Option(
        ..., "--sample-text", help="Sample memo markdown content"
    ),
    config: Path | None = typer.Option(
        None, "--config", "-c", help="Path to config.yaml"
    ),
) -> None:
    """Test tag-driven webhook rules locally on sample memo content."""
    cfg = load_config(config)
    cfg.rules.url_clipper.post_comment = False
    memo = Memo(name="memos/local-test", content=sample_text)

    client = MemosClient(cfg.memos.base_url, cfg.memos.access_token)
    registry = RuleRegistry()
    registry.register(UrlClipperRule(client, cfg.rules.url_clipper, cfg.llm))
    registry.register(TodoExportRule(cfg.rules.todo_export))

    async def _run() -> list[dict]:
        if rule:
            target = registry.get(rule)
            if target is None:
                raise typer.BadParameter(f"Unknown rule: {rule}")
            if not target.matches(memo):
                return []
            res = await target.run(memo)
            return [res] if res else []
        return await registry.run_all(memo)

    outcomes = asyncio.run(_run())
    if not outcomes:
        console.print("[yellow]No rules matched the provided sample text.[/]")
    else:
        console.print_json(data=outcomes)


if __name__ == "__main__":
    app()
