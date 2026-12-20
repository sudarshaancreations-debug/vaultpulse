# VaultPulse v1.0

Automated AI digests, bidirectional Obsidian/Markdown vault sync with visual conflict resolution, custom tag-driven webhook workflows, and a Bright Light-Mode Apple Liquid Glass dashboard for [usememos/memos](https://github.com/usememos/memos) (v26.10+ / v26.12+).

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/)

## What's New in v1.0

- **Side-by-Side Conflict Diff & One-Click Resolver:** Concurrent edits are preserved non-destructively in `.conflict.md` and surfaced in the Vault Sync UI with **Keep Local**, **Keep Remote**, and **Keep Both** actions (`GET /api/sync/conflicts`, `POST /api/sync/conflicts/{id}/resolve`).
- **Interactive Custom Tag Rule Builder:** Create, toggle, delete, and test custom `#tag` rules (`url_summary`, `todo_export`, `webhook_forward`, `append_tag`) persisted in SQLite (`GET/POST /api/rules`, `PATCH/DELETE /api/rules/{id}`).
- **Webhook Dead-Letter Queue & One-Click Replay:** Failed webhook deliveries store their raw payload and error message in SQLite for instant inspection and replay (`POST /api/webhooks/{id}/replay`).
- **Attachment / Media Link Sync:** Automatically downloads `/file/resources/...` media references into `<vault>/assets/` and rewrites local Markdown links so Obsidian renders images offline.
- **Bright Light-Mode Apple Liquid Glass UI:** Frosted pearl-white (`#F5F6F8`) glass panels (`backdrop-filter: blur(48px)`) with warm amber gold (`#D9A44E`) and matte crimson (`#C83A32`) accents on `127.0.0.1:3000`.

## Quick Start

### 1. Backend Setup

```bash
git clone https://github.com/sudarshaancreations-debug/vaultpulse.git
cd vaultpulse
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp config.example.yaml config.yaml
cp .env.example .env
```

### 2. Local Webhook Allowlist (Memos 26.10+)

When testing webhooks against a local Memos instance on `127.0.0.1:8788`, set the Memos server environment variable so it allows private-network webhook targets:

```bash
MEMOS_WEBHOOK_PRIVATE_NETWORK_ALLOWLIST=127.0.0.1
```

### 3. CLI Commands

```bash
# Start FastAPI webhook receiver, APScheduler, and live vault watcher on 127.0.0.1:8788
vaultpulse serve --config config.yaml --port 8788

# Run a one-off bidirectional sync with your Obsidian vault
vaultpulse sync --vault ~/Documents/Obsidian/Memos --once

# Generate a daily digest (dry-run prints to terminal)
vaultpulse digest --days 1 --dry-run

# Test tag-driven rules locally
vaultpulse test-rule --rule url_clipper --sample-text "Check https://example.com #clip"
```

### 4. Light-Mode Liquid Glass Frontend

```bash
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:3000` in your browser.

## Verification & Offline Tests

All Python tests run 100% offline using mocked `httpx` (`respx`) responses, temporary Markdown vaults, and offline LLM doubles:

```bash
ruff check src tests
pytest -v
cd frontend && npm run build
```

## License

MIT License. See [LICENSE](LICENSE) for details. Built for [usememos/memos](https://github.com/usememos/memos) (MIT).
