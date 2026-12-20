"""FastAPI webhook receiver, APScheduler, REST API, and WebSocket event feed."""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from dataclasses import asdict
from typing import Any, Literal

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from memos_pulse import __version__
from memos_pulse.client import Memo, MemosClient
from memos_pulse.config import PulseConfig
from memos_pulse.digest import DigestGenerator, LLMCompleter
from memos_pulse.rules.base import CustomRuleRunner, RuleRegistry
from memos_pulse.rules.todo_export import TodoExportRule
from memos_pulse.rules.url_clipper import UrlClipperRule
from memos_pulse.sync.engine import SyncEngine, VaultWatcher
from memos_pulse.sync.state import SyncStateStore
from memos_pulse.webhooks import (
    WebhookEvent,
    WebhookRouter,
    WebhookVerificationError,
    verify_standard_webhook,
)


class ResolveConflictRequest(BaseModel):
    strategy: Literal["keep_local", "keep_remote", "keep_both"]


class CreateRuleRequest(BaseModel):
    tag: str
    action_type: Literal["url_summary", "todo_export", "webhook_forward", "append_tag"]
    description: str = ""
    config: dict[str, Any] = Field(default_factory=dict)
    enabled: bool = True


class UpdateRuleRequest(BaseModel):
    tag: str | None = None
    action_type: Literal["url_summary", "todo_export", "webhook_forward", "append_tag"] | None = None
    description: str | None = None
    config: dict[str, Any] | None = None
    enabled: bool | None = None


class TestRuleRequest(BaseModel):
    content: str


class EventBroadcaster:
    """Manages active WebSocket clients for live dashboard updates."""

    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._connections.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self._connections.discard(ws)

    async def broadcast(self, event_type: str, data: dict[str, Any]) -> None:
        if not self._connections:
            return
        payload = json.dumps({"type": event_type, "data": data})
        dead: list[WebSocket] = []
        for ws in list(self._connections):
            try:
                await ws.send_text(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._connections.discard(ws)


def _build_registry(
    config: PulseConfig,
    client: MemosClient,
    completer: LLMCompleter | None = None,
) -> RuleRegistry:
    registry = RuleRegistry()
    registry.register(
        UrlClipperRule(
            memos_client=client,
            rule_config=config.rules.url_clipper,
            llm_config=config.llm,
            completer=completer,
        )
    )
    registry.register(TodoExportRule(config=config.rules.todo_export))
    return registry


def create_app(
    config: PulseConfig,
    memos_client: MemosClient | None = None,
    completer: LLMCompleter | None = None,
    enable_background: bool = True,
) -> FastAPI:
    """Create the FastAPI application for Memos Pulse."""
    store = SyncStateStore(config.sync.resolved_db_path)
    client = memos_client or MemosClient(
        base_url=config.memos.base_url,
        access_token=config.memos.access_token,
        timeout_seconds=config.memos.timeout_seconds,
    )
    registry = _build_registry(config, client, completer=completer)
    custom_runner = CustomRuleRunner(store=store, registry=registry, client=client)
    router = WebhookRouter(store=store, deduplicate=config.webhooks.deduplicate)
    broadcaster = EventBroadcaster()

    async def handle_memo_event(event: WebhookEvent) -> dict[str, Any] | None:
        outcomes = await custom_runner.run_matching(event.memo)
        return {"memo_uid": event.memo.uid, "outcomes": outcomes} if outcomes else None

    router.on("memo.created", handle_memo_event)
    router.on("memo.updated", handle_memo_event)
    router.on("memo.comment.created", handle_memo_event)

    digest_gen = DigestGenerator(
        memos_client=client,
        llm_config=config.llm,
        digest_config=config.digest,
        completer=completer,
        store=store,
    )
    sync_engine = SyncEngine(client=client, config=config.sync, store=store)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        scheduler: AsyncIOScheduler | None = None
        watcher: VaultWatcher | None = None
        if enable_background:
            scheduler = AsyncIOScheduler()
            if config.digest.enabled:
                scheduler.add_job(
                    digest_gen.generate,
                    CronTrigger.from_crontab(config.digest.daily_cron),
                    kwargs={"days": 1, "space": config.memos.default_space or None},
                    id="daily_digest",
                )
                scheduler.add_job(
                    digest_gen.generate,
                    CronTrigger.from_crontab(config.digest.weekly_cron),
                    kwargs={"days": 7, "space": config.memos.default_space or None},
                    id="weekly_digest",
                )
            if config.sync.enabled:
                scheduler.add_job(
                    sync_engine.sync_once,
                    "interval",
                    seconds=config.sync.poll_interval_seconds,
                    kwargs={"space": config.memos.default_space or None},
                    id="vault_sync",
                )
                if config.sync.watch_filesystem:
                    watcher = VaultWatcher(sync_engine, asyncio.get_running_loop())
                    watcher.start()
            scheduler.start()
        try:
            yield
        finally:
            if watcher is not None:
                watcher.stop()
            if scheduler is not None:
                scheduler.shutdown(wait=False)

    app = FastAPI(title="Memos Pulse", version=__version__, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:3000", "http://localhost:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.config = config
    app.state.store = store
    app.state.client = client
    app.state.registry = registry
    app.state.custom_runner = custom_runner
    app.state.router = router
    app.state.digest_gen = digest_gen
    app.state.sync_engine = sync_engine

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "version": __version__,
            "memos_url": config.memos.base_url,
            "vault_dir": str(config.sync.resolved_vault_dir),
            "llm_provider": config.llm.provider,
        }

    @app.post("/webhooks/memos")
    async def receive_webhook(request: Request) -> dict[str, Any]:
        raw_body = await request.body()
        webhook_id = request.headers.get("webhook-id") or "unsigned-local"
        if config.webhooks.secret:
            try:
                verify_standard_webhook(
                    secret=config.webhooks.secret,
                    webhook_id=request.headers.get("webhook-id"),
                    timestamp=request.headers.get("webhook-timestamp"),
                    signature_header=request.headers.get("webhook-signature"),
                    payload=raw_body,
                    max_age_seconds=config.webhooks.max_age_seconds,
                )
            except WebhookVerificationError as exc:
                store.record_webhook_delivery(
                    webhook_id=f"rejected:{webhook_id}",
                    event_type="rejected",
                    memo_uid="",
                    status="rejected",
                    signature_valid=False,
                    results=[],
                    error_message=str(exc),
                )
                raise HTTPException(status_code=401, detail=str(exc)) from exc

        try:
            payload = json.loads(raw_body.decode("utf-8")) if raw_body else {}
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=400, detail="Invalid JSON payload") from exc

        result = await router.dispatch(webhook_id, payload)
        await broadcaster.broadcast("webhook", result)
        return result

    @app.post("/api/webhooks/{webhook_id}/replay")
    async def replay_webhook(webhook_id: str) -> dict[str, Any]:
        try:
            result = await router.replay(webhook_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        await broadcaster.broadcast("webhook", result)
        return result

    @app.get("/api/sync/status")
    async def sync_status() -> dict[str, Any]:
        records = [asdict(r) for r in store.list_all()]
        return {
            "vault_dir": str(config.sync.resolved_vault_dir),
            "records": records,
            "last_report": asdict(sync_engine.last_report) if sync_engine.last_report else None,
        }

    @app.post("/api/sync/run")
    async def trigger_sync() -> dict[str, Any]:
        report = await sync_engine.sync_once(space=config.memos.default_space or None)
        payload = asdict(report)
        await broadcaster.broadcast("sync", payload)
        return payload

    @app.get("/api/sync/conflicts")
    async def list_conflicts() -> dict[str, Any]:
        conflicts = [
            {
                "id": rec.memo_uid,
                "memo_uid": rec.memo_uid,
                "memo_name": rec.memo_name,
                "file_path": rec.file_path,
                "conflict_path": rec.conflict_path,
                "local_content": rec.local_content,
                "remote_content": rec.remote_content,
                "local_updated_at": rec.local_updated_at,
                "remote_updated_at": rec.remote_updated_at,
            }
            for rec in store.list_conflicts()
        ]
        return {"conflicts": conflicts}

    @app.post("/api/sync/conflicts/{conflict_id}/resolve")
    async def resolve_conflict(
        conflict_id: str, body: ResolveConflictRequest
    ) -> dict[str, Any]:
        try:
            record = await sync_engine.resolve_conflict(conflict_id, body.strategy)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        payload = asdict(record)
        await broadcaster.broadcast("sync", {"resolved": conflict_id, "strategy": body.strategy})
        return payload

    @app.get("/api/digests")
    async def list_digests() -> dict[str, Any]:
        return {
            "daily_cron": config.digest.daily_cron,
            "weekly_cron": config.digest.weekly_cron,
            "runs": store.list_digest_runs(),
        }

    @app.post("/api/digests/run")
    async def trigger_digest(days: int = 1, dry_run: bool = False) -> dict[str, Any]:
        result = await digest_gen.generate(
            days=days,
            space=config.memos.default_space or None,
            dry_run=dry_run,
        )
        created = result.get("created_memo")
        payload = {
            "memo_count": result["memo_count"],
            "space_count": result.get("space_count", 0),
            "posted": result["posted"],
            "content": result["content"],
            "created_uid": created.uid if created else None,
        }
        await broadcaster.broadcast("digest", payload)
        return payload

    @app.get("/api/webhooks/logs")
    async def webhook_logs() -> dict[str, Any]:
        return {"deliveries": store.list_webhook_deliveries()}

    @app.get("/api/rules")
    async def list_rules() -> dict[str, Any]:
        return {"rules": store.list_custom_rules()}

    @app.post("/api/rules")
    async def create_rule(body: CreateRuleRequest) -> dict[str, Any]:
        created = store.create_custom_rule(
            tag=body.tag,
            action_type=body.action_type,
            description=body.description,
            config=body.config,
            enabled=body.enabled,
        )
        return {"rule": created}

    @app.patch("/api/rules/{rule_id}")
    async def update_rule(rule_id: int, body: UpdateRuleRequest) -> dict[str, Any]:
        updated = store.update_custom_rule(
            rule_id,
            tag=body.tag,
            action_type=body.action_type,
            description=body.description,
            config=body.config,
            enabled=body.enabled,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail=f"Unknown rule id: {rule_id}")
        return {"rule": updated}

    @app.delete("/api/rules/{rule_id}")
    async def delete_rule(rule_id: int) -> dict[str, Any]:
        if not store.delete_custom_rule(rule_id):
            raise HTTPException(status_code=404, detail=f"Unknown rule id: {rule_id}")
        return {"deleted": rule_id}

    @app.post("/api/rules/test")
    async def test_rules(body: TestRuleRequest) -> dict[str, Any]:
        memo = Memo(name="memos/local-test", content=body.content)
        outcomes = await custom_runner.run_matching(memo)
        return {"outcomes": outcomes}

    @app.websocket("/ws/events")
    async def ws_events(websocket: WebSocket) -> None:
        await broadcaster.connect(websocket)
        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            broadcaster.disconnect(websocket)

    return app
