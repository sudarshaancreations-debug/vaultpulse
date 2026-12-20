"""Shared pytest fixtures for offline Memos Pulse tests."""

from __future__ import annotations

import base64
from pathlib import Path

import pytest

from memos_pulse.config import PulseConfig

TEST_WEBHOOK_SECRET = "whsec_" + base64.b64encode(
    b"super-secret-signing-key-32-bytes!"
).decode("ascii")


@pytest.fixture()
def pulse_config(tmp_path: Path) -> PulseConfig:
    cfg = PulseConfig()
    cfg.memos.base_url = "http://127.0.0.1:5230"
    cfg.memos.access_token = "memos_pat_test_token"
    cfg.webhooks.secret = TEST_WEBHOOK_SECRET
    cfg.sync.vault_dir = str(tmp_path / "vault")
    cfg.sync.db_path = str(tmp_path / "pulse.db")
    cfg.rules.todo_export.json_export_path = str(tmp_path / "todos.json")
    cfg.rules.todo_export.markdown_export_path = str(tmp_path / "todos.md")
    cfg.llm.provider = "fallback"
    return cfg
