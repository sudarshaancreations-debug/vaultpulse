"""Configuration models and YAML/env loader for Memos Pulse."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field


class MemosConfig(BaseModel):
    base_url: str = "http://127.0.0.1:5230"
    access_token: str = ""
    timeout_seconds: float = 15.0
    default_space: str = ""


class ServerConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8788


class WebhooksConfig(BaseModel):
    secret: str = ""
    max_age_seconds: int = 300
    deduplicate: bool = True


class LLMConfig(BaseModel):
    provider: str = "ollama"
    base_url: str = "http://127.0.0.1:11434/v1"
    api_key: str = "ollama"
    model: str = "llama3.2"
    temperature: float = 0.3


class DigestConfig(BaseModel):
    enabled: bool = True
    daily_cron: str = "0 21 * * *"
    weekly_cron: str = "0 20 * * 0"
    visibility: Literal["PRIVATE", "PROTECTED", "PUBLIC"] = "PRIVATE"
    post_back: bool = True
    digest_tag: str = "#digest"


class SyncConfig(BaseModel):
    enabled: bool = True
    vault_dir: str = "~/Documents/Obsidian/Memos"
    db_path: str = ".memos-pulse/pulse.db"
    poll_interval_seconds: int = 30
    watch_filesystem: bool = True

    @property
    def resolved_vault_dir(self) -> Path:
        return Path(self.vault_dir).expanduser().resolve()

    @property
    def resolved_db_path(self) -> Path:
        return Path(self.db_path).expanduser().resolve()


class UrlClipperConfig(BaseModel):
    enabled: bool = True
    trigger_tag: str = "#clip"
    max_chars: int = 4000
    post_comment: bool = True


class TodoExportConfig(BaseModel):
    enabled: bool = True
    trigger_tag: str = "#todo"
    json_export_path: str = ".memos-pulse/todos.json"
    markdown_export_path: str = ".memos-pulse/todos.md"


class RulesConfig(BaseModel):
    url_clipper: UrlClipperConfig = Field(default_factory=UrlClipperConfig)
    todo_export: TodoExportConfig = Field(default_factory=TodoExportConfig)


class PulseConfig(BaseModel):
    memos: MemosConfig = Field(default_factory=MemosConfig)
    server: ServerConfig = Field(default_factory=ServerConfig)
    webhooks: WebhooksConfig = Field(default_factory=WebhooksConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    digest: DigestConfig = Field(default_factory=DigestConfig)
    sync: SyncConfig = Field(default_factory=SyncConfig)
    rules: RulesConfig = Field(default_factory=RulesConfig)


def load_config(config_path: str | Path | None = None) -> PulseConfig:
    """Load configuration from YAML file and apply environment variable overrides."""
    data: dict = {}
    if config_path is not None:
        path = Path(config_path).expanduser()
        if path.exists():
            raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            if not isinstance(raw, dict):
                raise ValueError(f"Expected mapping at root of {path}")
            data = raw

    cfg = PulseConfig.model_validate(data)

    if env_url := os.getenv("MEMOS_PULSE_BASE_URL"):
        cfg.memos.base_url = env_url
    if env_token := os.getenv("MEMOS_PULSE_ACCESS_TOKEN"):
        cfg.memos.access_token = env_token
    if env_secret := os.getenv("MEMOS_PULSE_WEBHOOK_SECRET"):
        cfg.webhooks.secret = env_secret
    if env_provider := os.getenv("MEMOS_PULSE_LLM_PROVIDER"):
        cfg.llm.provider = env_provider
    if env_llm_key := os.getenv("MEMOS_PULSE_LLM_API_KEY"):
        cfg.llm.api_key = env_llm_key
    if env_llm_url := os.getenv("MEMOS_PULSE_LLM_BASE_URL"):
        cfg.llm.base_url = env_llm_url
    if env_llm_model := os.getenv("MEMOS_PULSE_LLM_MODEL"):
        cfg.llm.model = env_llm_model

    return cfg
