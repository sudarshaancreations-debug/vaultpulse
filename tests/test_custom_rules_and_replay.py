"""Offline tests for custom tag rule CRUD APIs and dead-letter webhook replay."""

from __future__ import annotations

import json
import time

from fastapi.testclient import TestClient
from tests.conftest import TEST_WEBHOOK_SECRET

from memos_pulse.client import MemosClient
from memos_pulse.main import create_app
from memos_pulse.webhooks import WebhookEvent, sign_standard_webhook


def test_custom_rules_crud_and_toggle(pulse_config) -> None:
    client = MemosClient(pulse_config.memos.base_url, pulse_config.memos.access_token)
    app = create_app(pulse_config, memos_client=client, enable_background=False)

    with TestClient(app) as api_client:
        initial = api_client.get("/api/rules").json()["rules"]
        assert len(initial) == 3

        created = api_client.post(
            "/api/rules",
            json={
                "tag": "#reading",
                "action_type": "append_tag",
                "description": "Tag reading items with #inbox",
                "config": {"tag": "#inbox"},
                "enabled": True,
            },
        )
        assert created.status_code == 200
        rule = created.json()["rule"]
        assert rule["tag"] == "#reading"
        rule_id = rule["id"]

        toggled = api_client.patch(f"/api/rules/{rule_id}", json={"enabled": False})
        assert toggled.status_code == 200
        assert toggled.json()["rule"]["enabled"] is False

        test_resp = api_client.post(
            "/api/rules/test",
            json={"content": "Read paper #reading"},
        )
        assert test_resp.status_code == 200
        assert test_resp.json()["outcomes"] == []

        re_enabled = api_client.patch(f"/api/rules/{rule_id}", json={"enabled": True})
        assert re_enabled.json()["rule"]["enabled"] is True

        test_resp_2 = api_client.post(
            "/api/rules/test",
            json={"content": "Read paper #reading"},
        )
        assert test_resp_2.json()["outcomes"][0]["appended_tag"] == "#inbox"

        deleted = api_client.delete(f"/api/rules/{rule_id}")
        assert deleted.status_code == 200
        assert len(api_client.get("/api/rules").json()["rules"]) == 3


def test_webhook_dead_letter_and_replay(pulse_config) -> None:
    pulse_config.rules.url_clipper.enabled = False
    client = MemosClient(pulse_config.memos.base_url, pulse_config.memos.access_token)
    app = create_app(pulse_config, memos_client=client, enable_background=False)

    should_fail = {"flag": True}

    async def flaky_handler(event: WebhookEvent) -> dict:
        if should_fail["flag"]:
            raise RuntimeError("Downstream timeout")
        return {"ok": True, "memo_uid": event.memo.uid}

    app.state.router.on("memo.created", flaky_handler)

    payload = {
        "activityType": "memo.created",
        "memo": {"name": "memos/dlq1", "content": "Hello DLQ"},
    }
    raw = json.dumps(payload).encode("utf-8")
    now = int(time.time())
    sig = sign_standard_webhook(TEST_WEBHOOK_SECRET, "wh_dlq_1", now, raw)

    with TestClient(app) as api_client:
        resp = api_client.post(
            "/webhooks/memos",
            content=raw,
            headers={
                "webhook-id": "wh_dlq_1",
                "webhook-timestamp": str(now),
                "webhook-signature": sig,
            },
        )
        assert resp.status_code == 200
        assert resp.json()["code"] == 0
        assert resp.json()["status"] == "failed"

        logs = api_client.get("/api/webhooks/logs").json()["deliveries"]
        assert logs[0]["status"] == "failed"
        assert "Downstream timeout" in logs[0]["error_message"]

        should_fail["flag"] = False
        replayed = api_client.post("/api/webhooks/wh_dlq_1/replay")
        assert replayed.status_code == 200
        assert replayed.json()["status"] == "processed"

        logs_after = api_client.get("/api/webhooks/logs").json()["deliveries"]
        assert logs_after[0]["status"] == "processed"
