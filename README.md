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
```

**OpenAI:**
```bash
export OPENAI_API_KEY=your-key
export EMBEDDING_PROVIDER=openai
export EMBEDDING_MODEL=text-embedding-3-large
```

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

## Architecture Notes

- **`sync_turn`** does **not** auto-extract facts — every-turn extraction floods the brain with noise. Agent should proactively call `gbrain_put` for important facts.
- **`queue_prefetch`** runs background search before each turn for fast recall.
- **Session logs** (`sessions/*`) are automatically filtered from search and profile results.
- **Embedding**: new pages need `gbrain embed <slug>` to be searchable. Run `gbrain embed --all` after bulk imports.

## License

MIT
