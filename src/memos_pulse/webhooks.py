"""Standard Webhooks HMAC-SHA256 verification, dead-letter queue, and replay router."""

from __future__ import annotations

import base64
import hashlib
import hmac
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from memos_pulse.client import Memo
from memos_pulse.sync.state import SyncStateStore


class WebhookVerificationError(ValueError):
    """Raised when a Standard Webhooks signature or timestamp check fails."""


def decode_webhook_secret(secret: str) -> bytes:
    """Decode a Standard Webhooks secret (`whsec_<base64>` or raw base64/text)."""
    if not secret:
        raise WebhookVerificationError("Webhook secret is not configured")
    raw = secret[6:] if secret.startswith("whsec_") else secret
    try:
        return base64.b64decode(raw, validate=True)
    except Exception:
        return raw.encode("utf-8")


def sign_standard_webhook(
    secret: str,
    webhook_id: str,
    timestamp: str | int,
    payload: bytes | str,
) -> str:
    """Generate a Standard Webhooks `v1,<base64>` signature header value."""
    key = decode_webhook_secret(secret)
    body_str = payload.decode("utf-8") if isinstance(payload, bytes) else payload
    signed_content = f"{webhook_id}.{timestamp}.{body_str}".encode()
    digest = hmac.new(key, signed_content, hashlib.sha256).digest()
    return f"v1,{base64.b64encode(digest).decode('ascii')}"


def verify_standard_webhook(
    secret: str,
    webhook_id: str | None,
    timestamp: str | None,
    signature_header: str | None,
    payload: bytes,
    max_age_seconds: int = 300,
    now: float | None = None,
) -> None:
    """Verify Standard Webhooks headers (`webhook-id`, `webhook-timestamp`, `webhook-signature`)."""
    if not webhook_id or not timestamp or not signature_header:
        raise WebhookVerificationError(
            "Missing required Standard Webhooks headers (webhook-id, webhook-timestamp, webhook-signature)"
        )

    try:
        ts_int = int(timestamp)
    except ValueError as exc:
        raise WebhookVerificationError("Invalid webhook-timestamp header") from exc

    current_time = time.time() if now is None else now
    if abs(current_time - ts_int) > max_age_seconds:
        raise WebhookVerificationError("Webhook timestamp is outside allowed tolerance")

    expected = sign_standard_webhook(secret, webhook_id, ts_int, payload)
    expected_sig = expected.split(",", 1)[1]

    candidates = [part.strip() for part in signature_header.split(" ") if part.strip()]
    for candidate in candidates:
        if not candidate.startswith("v1,"):
            continue
        provided_sig = candidate.split(",", 1)[1]
        if hmac.compare_digest(expected_sig, provided_sig):
            return

    raise WebhookVerificationError("Webhook signature mismatch")


@dataclass
class WebhookEvent:
    """Normalized Memos webhook event."""

    webhook_id: str
    event_type: str
    memo: Memo
    raw: dict[str, Any] = field(default_factory=dict)


RuleHandler = Callable[[WebhookEvent], Awaitable[dict[str, Any] | None]]


class WebhookRouter:
    """Routes verified Memos webhook events with SQLite dead-letter queue & replay."""

    def __init__(
        self,
        store: SyncStateStore | None = None,
        deduplicate: bool = True,
    ) -> None:
        self.store = store
        self.deduplicate = deduplicate
        self._seen_mem: set[str] = set()
        self._handlers: dict[str, list[RuleHandler]] = {}

    def on(self, event_type: str, handler: RuleHandler) -> None:
        self._handlers.setdefault(event_type, []).append(handler)

    def _is_duplicate(self, webhook_id: str) -> bool:
        if not self.deduplicate:
            return False
        if self.store is not None:
            return self.store.has_webhook_delivery(webhook_id)
        return webhook_id in self._seen_mem

    def parse_event(self, webhook_id: str, payload: dict[str, Any]) -> WebhookEvent:
        event_type = (
            payload.get("activityType")
            or payload.get("event")
            or payload.get("type")
            or "memo.created"
        )
        if event_type.startswith("memos."):
            event_type = event_type[len("memos.") :]

        memo_data = payload.get("memo")
        if memo_data is None and isinstance(payload.get("data"), dict):
            memo_data = payload["data"].get("memo", payload["data"])
        if memo_data is None:
            memo_data = {}

        memo = Memo.model_validate(memo_data)
        return WebhookEvent(
            webhook_id=webhook_id,
            event_type=event_type,
            memo=memo,
            raw=payload,
        )

    async def _execute_handlers(self, event: WebhookEvent) -> list[dict[str, Any]]:
        handlers = list(self._handlers.get(event.event_type, []))
        handlers.extend(self._handlers.get("*", []))
        results: list[dict[str, Any]] = []
        for handler in handlers:
            res = await handler(event)
            if res is not None:
                results.append(res)
        return results

    async def dispatch(
        self,
        webhook_id: str,
        payload: dict[str, Any],
        *,
        bypass_dedup: bool = False,
    ) -> dict[str, Any]:
        if not bypass_dedup and self._is_duplicate(webhook_id):
            return {"code": 0, "status": "duplicate", "webhook_id": webhook_id, "results": []}

        event = self.parse_event(webhook_id, payload)
        self._seen_mem.add(webhook_id)

        try:
            results = await self._execute_handlers(event)
            status = "processed"
            error_msg = ""
        except Exception as exc:
            results = []
            status = "failed"
            error_msg = str(exc)

        if self.store is not None:
            self.store.record_webhook_delivery(
                webhook_id=webhook_id,
                event_type=event.event_type,
                memo_uid=event.memo.uid,
                status=status,
                signature_valid=True,
                results=results,
                payload=payload,
                error_message=error_msg,
            )

        response: dict[str, Any] = {
            "code": 0,
            "status": status,
            "webhook_id": webhook_id,
            "event_type": event.event_type,
            "memo_uid": event.memo.uid,
            "results": results,
        }
        if error_msg:
            response["error"] = error_msg
        return response

    async def replay(self, webhook_id: str) -> dict[str, Any]:
        """Re-run a stored webhook delivery from the dead-letter queue."""
        if self.store is None:
            raise RuntimeError("Replay requires a configured SyncStateStore")
        delivery = self.store.get_webhook_delivery(webhook_id)
        if delivery is None:
            raise KeyError(f"Unknown webhook_id: {webhook_id}")
        return await self.dispatch(
            webhook_id,
            delivery.get("payload") or {},
            bypass_dedup=True,
        )
