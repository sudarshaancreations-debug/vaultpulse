"""Offline tests for Standard Webhooks verification, replay protection, and routing."""

from __future__ import annotations

import json
import time

import pytest
from fastapi.testclient import TestClient
from tests.conftest import TEST_WEBHOOK_SECRET

from memos_pulse.client import MemosClient
from memos_pulse.main import create_app
from memos_pulse.webhooks import (
    WebhookVerificationError,
    sign_standard_webhook,
    verify_standard_webhook,
)


class FakeCompleter:
    async def complete(self, system_prompt: str, user_prompt: str) -> str:
        return "- Summary bullet"


def test_verify_standard_webhook_valid_and_invalid() -> None:
    now = 1_700_000_000
    payload = b'{"activityType":"memo.created","memo":{"name":"memos/abc","content":"hello"}}'
    sig = sign_standard_webhook(TEST_WEBHOOK_SECRET, "msg_1", now, payload)

    verify_standard_webhook(
        secret=TEST_WEBHOOK_SECRET,
        webhook_id="msg_1",
        timestamp=str(now),
        signature_header=sig,
        payload=payload,
        max_age_seconds=300,
        now=now + 10,
    )

    with pytest.raises(WebhookVerificationError, match="mismatch"):
        verify_standard_webhook(
            secret=TEST_WEBHOOK_SECRET,
            webhook_id="msg_1",
            timestamp=str(now),
            signature_header="v1,invalid",
            payload=payload,
            now=now + 10,
        )

    with pytest.raises(WebhookVerificationError, match="tolerance"):
        verify_standard_webhook(
            secret=TEST_WEBHOOK_SECRET,
            webhook_id="msg_1",
            timestamp=str(now - 1000),
            signature_header=sig,
            payload=payload,
            max_age_seconds=300,
            now=now,
        )

    with pytest.raises(WebhookVerificationError, match="Missing"):
        verify_standard_webhook(
            secret=TEST_WEBHOOK_SECRET,
            webhook_id=None,
            timestamp=str(now),
            signature_header=sig,
            payload=payload,
            now=now,
        )


def test_webhook_endpoint_returns_code_zero_and_deduplicates(pulse_config) -> None:
    pulse_config.rules.url_clipper.enabled = False
    client = MemosClient(pulse_config.memos.base_url, pulse_config.memos.access_token)
    app = create_app(
        pulse_config,
        memos_client=client,
        completer=FakeCompleter(),
        enable_background=False,
    )

    payload = {
        "activityType": "memos.memo.created",
        "memo": {
            "name": "memos/todo123",
            "content": "Sprint tasks #todo\n- [ ] Ship memos-pulse\n- [x] Write spec",
            "visibility": "PRIVATE",
        },
    }
    raw = json.dumps(payload).encode("utf-8")
    now = int(time.time())
    sig = sign_standard_webhook(TEST_WEBHOOK_SECRET, "wh_evt_1", now, raw)

    with TestClient(app) as test_client:
        bad = test_client.post(
            "/webhooks/memos",
            content=raw,
            headers={
                "webhook-id": "wh_evt_1",
                "webhook-timestamp": str(now),
                "webhook-signature": "v1,wrong",
            },
        )
        assert bad.status_code == 401

        ok = test_client.post(
            "/webhooks/memos",
            content=raw,
            headers={
                "webhook-id": "wh_evt_1",
                "webhook-timestamp": str(now),
                "webhook-signature": sig,
            },
        )
        assert ok.status_code == 200
        body = ok.json()
        assert body["code"] == 0
        assert body["status"] == "processed"
        assert body["event_type"] == "memo.created"
        assert body["memo_uid"] == "todo123"

        dup = test_client.post(
            "/webhooks/memos",
            content=raw,
            headers={
                "webhook-id": "wh_evt_1",
                "webhook-timestamp": str(now),
                "webhook-signature": sig,
            },
        )
        assert dup.status_code == 200
        assert dup.json()["code"] == 0
        assert dup.json()["status"] == "duplicate"
