# GBrain Memory Plugin

GBrain-backed persistent memory for Hermes Agent. Uses Garry Tan's [GBrain](https://github.com/garrytan/gbrain) as the backend — local-first, zero subscription, full data ownership.

## Features

- **Semantic search** via GBrain's hybrid RRF + query expansion
- **Full memory dump** via `gbrain_profile`
- **Explicit memory writes** via `gbrain_put` (verbatim storage, no LLM extraction)
- **Circuit breaker** — avoids hammering a unavailable backend
- **Background prefetch** — non-blocking recall before each turn
- **Local-first** — all data stored in your own brain directory (no cloud dependency)

## Setup

```bash
hermes memory setup    # select "gbrain"
```

Or manually:

```bash
hermes config set memory.provider gbrain
```

## Configuration

Configuration is read from environment variables or `$HERMES_HOME/gbrain_memory.json`.

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `BRAIN_DIR` | `~/brain` | Local brain directory |
| `GBRAIN_BRAIN_URL` | _(empty)_ | Remote Supabase brain URL (overrides brain_dir) |
| `GBRAIN_API_KEY` | _(empty)_ | Supabase anon key (for remote brains) |

### Example

```bash
export BRAIN_DIR=~/brain
export GBRAIN_BRAIN_URL=https://xxx.supabase.co
export GBRAIN_API_KEY=eyJ...
```

Or via `$HERMES_HOME/gbrain_memory.json`:

```json
{
  "brain_dir": "/Users/xujian/brain",
  "brain_url": "",
  "api_key": ""
}
```

## GBrain Installation

If you don't already have GBrain:

```bash
git clone https://github.com/garrytan/gbrain ~/.hermes-home/gbrain
cd ~/.hermes-home/gbrain && bun install
~/.hermes-home/gbrain/gbrain init   # creates ~/brain with PGLite
```

## Tool Schemas

| Tool | Description |
|------|-------------|
| `gbrain_profile` | List all stored pages (full memory dump) |
| `gbrain_search` | Hybrid semantic search, returns top-k ranked results |
| `gbrain_put` | Write/update a page (slug + markdown content) |
| `gbrain_get` | Retrieve a specific page by slug |

## Architecture

- **sync_turn**: Lightweight — invalidates profile cache only. No automatic fact extraction (avoids flooding the brain with noise).
- **queue_prefetch**: Background semantic search before each turn.
- **Tool calls**: Direct `gbrain put` / `gbrain query` / `gbrain list` via subprocess.
- **Circuit breaker**: After 5 consecutive failures, pauses for 120s to avoid hammering the backend.
