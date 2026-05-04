# GBrain Memory Plugin

> GBrain memory plugin for Hermes Agent — local-first, zero subscription, full data ownership.

[中文](README_zh.md)

## Overview

This plugin uses [Garry Tan's GBrain](https://github.com/garrytan/gbrain) as the backend memory store for Hermes Agent. GBrain is a local-first personal knowledge brain built on PGLite + pgvector — no subscriptions, no cloud dependency.

## Prerequisites

### 1. Install GBrain

```bash
git clone https://github.com/garrytan/gbrain ~/.hermes-home/gbrain
cd ~/.hermes-home/gbrain && bun install
~/.hermes-home/gbrain/gbrain init   # creates ~/brain with PGLite
```

### 2. Configure Embedding Provider

Semantic search requires an embedding provider. Any OpenAI-compatible endpoint works.

**Bailian (阿里云百炼):**
```bash
export BAILIAN_EMBEDDING_KEY=your-key
export EMBEDDING_PROVIDER=bailian
export BAILIAN_EMBEDDING_TEXT_MODEL=text-embedding-v4
export BAILIAN_EMBEDDING_URL=https://dashscope.aliyuncs.com/api/v1/services/embeddings/text-embedding/text-embedding
```

**OpenAI:**
```bash
export OPENAI_API_KEY=***
export EMBEDDING_PROVIDER=openai
export EMBEDDING_MODEL=text-embedding-3-large
```

> **Note:** The plugin automatically reads embedding env vars from `~/.env/hermes-evolution.zsh` (loaded by `.zshrc`). No manual `export` needed after initial setup.

## Installation

```bash
hermes memory setup
# select "gbrain"
```

Or manually:
```bash
hermes config set memory.provider gbrain
```

## Configuration

Environment variables or `$HERMES_HOME/gbrain_memory.json`:

| Key | Default | Description |
|-----|---------|-------------|
| `BRAIN_DIR` | `~/brain` | Local brain directory |
| `GBRAIN_BRAIN_URL` | _(empty)_ | Remote Supabase URL (overrides brain_dir) |
| `GBRAIN_API_KEY` | _(empty)_ | Supabase anon key (for remote brains) |

## Tool Schemas

| Tool | Description |
|------|-------------|
| `gbrain_profile` | List all concept pages (session logs excluded) |
| `gbrain_search` | Hybrid semantic search, returns ranked results |
| `gbrain_put` | Write/update a memory page (slug + markdown content) |
| `gbrain_get` | Retrieve a specific page by slug |

## Session Import

Import Hermes session history into GBrain for persistent memory:

```bash
# Full import
python3 ~/.hermes/scripts/session-to-gbrain.py

# Dry run (see what would be imported)
python3 ~/.hermes/scripts/session-to-gbrain.py --dry-run
```

The script:
- Scans `~/.hermes/sessions/` for session JSON files
- Filters noise (ephemeral sessions, tool call outputs, context compaction markers)
- Deduplicates via MD5 checksum stored in `~/.hermes-home/gbrain/export-history/`
- Automatically runs `gbrain embed` on imported sessions

Set up a cron job for incremental import every 5 minutes:
```bash
hermes cron create --name session-to-gbrain --schedule "5m" \
  --prompt "source ~/.env/hermes-evolution.zsh && python3 ~/.hermes/scripts/session-to-gbrain.py"
```

## Architecture Notes

- **`sync_turn`** does **not** auto-extract facts — every-turn extraction floods the brain with noise. Agent should proactively call `gbrain_put` for important facts.
- **`queue_prefetch`** runs background search before each turn for fast recall.
- **Session logs** (`sessions/*`) are automatically filtered from search and profile results.
- **Embedding**: the plugin automatically injects Bailian/OpenAI env vars into the gbrain subprocess, so no manual `source` is needed when Hermes starts.
- **Bailian API**: the gbrain embedding service has been patched to batch texts in groups of 10 (Bailian's API limit) rather than the default 100.

## License

MIT
