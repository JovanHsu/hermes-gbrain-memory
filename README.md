# GBrain Memory Plugin

> GBrain memory plugin for Hermes Agent — local-first, zero subscription, full data ownership.

[English](#english) | [中文](#中文)

---

## English

### Overview

This plugin uses [Garry Tan's GBrain](https://github.com/garrytan/gbrain) as the backend memory store for Hermes Agent. GBrain is a local-first personal knowledge brain built on PGLite + pgvector — no subscriptions, no cloud dependency.

### Features

- **Semantic search** — hybrid RRF + query expansion via `gbrain query`
- **Full memory dump** — list all concept pages via `gbrain_profile`
- **Explicit memory writes** — store verbatim content via `gbrain_put`
- **Page retrieval** — read specific pages via `gbrain_get`
- **Background prefetch** — non-blocking recall before each turn
- **Circuit breaker** — pauses after 5 consecutive failures to avoid hammering the backend

### Prerequisites

1. **GBrain installed** (if not already):

   ```bash
   git clone https://github.com/garrytan/gbrain ~/.hermes-home/gbrain
   cd ~/.hermes-home/gbrain && bun install
   ~/.hermes-home/gbrain/gbrain init   # creates ~/brain with PGLite
   ```

2. **Embedding provider configured** (required for semantic search):

   GBrain needs an embedding provider for vector search. Bailian (阿里云百炼) is configured in your environment:

   ```bash
   export BAILIAN_EMBEDDING_KEY=your-key
   export EMBEDDING_PROVIDER=bailian
   export BAILIAN_EMBEDDING_TEXT_MODEL=text-embedding-v4
   ```

   Or any OpenAI-compatible endpoint:

   ```bash
   export OPENAI_API_KEY=your-key
   export EMBEDDING_PROVIDER=openai
   export EMBEDDING_MODEL=text-embedding-3-large
   ```

### Installation

```bash
hermes memory setup
# select "gbrain"
```

Or manually:

```bash
hermes config set memory.provider gbrain
```

### Configuration

| Config File | Key | Default | Description |
|------------|------|---------|-------------|
| `BRAIN_DIR` | — | `~/brain` | Local brain directory |
| `GBRAIN_BRAIN_URL` | — | _(empty)_ | Remote Supabase URL (overrides brain_dir) |
| `GBRAIN_API_KEY` | — | _(empty)_ | Supabase anon key (for remote brains) |

Or via `$HERMES_HOME/gbrain_memory.json`:

```json
{
  "brain_dir": "/Users/you/brain",
  "brain_url": "",
  "api_key": ""
}
```

### Tool Schemas

| Tool | Description |
|------|-------------|
| `gbrain_profile` | List all concept pages (session logs excluded) |
| `gbrain_search` | Hybrid semantic search, returns ranked results |
| `gbrain_put` | Write/update a memory page (slug + markdown content) |
| `gbrain_get` | Retrieve a specific page by slug |

### Architecture Notes

- **`sync_turn`** does **not** auto-extract facts — every-turn extraction floods the brain with noise. Agent should proactively call `gbrain_put` for important facts.
- **`queue_prefetch`** runs background search before each turn for fast recall.
- **Session logs** (`sessions/*`) are automatically filtered from search and profile results.
- **Embedding**: new pages need `gbrain embed <slug>` to be searchable. Consider running `gbrain embed --all` after bulk imports.

---

## 中文

### 简介

本插件将 [Garry Tan 的 GBrain](https://github.com/garrytan/gbrain) 作为 Hermes Agent 的后端记忆存储。GBrain 是本地优先的个人知识大脑，基于 PGLite + pgvector 构建——无需订阅、无云端依赖。

### 功能特性

- **语义搜索** — 通过 `gbrain query` 实现 RRF 混合搜索 + 查询扩展
- **记忆总览** — 通过 `gbrain_profile` 列出所有概念页
- **显式写入** — 通过 `gbrain_put` 原样存储内容
- **页面读取** — 通过 `gbrain_get` 按 slug 读取指定页面
- **后台预取** — 每轮对话前非阻塞召回相关记忆
- **熔断机制** — 连续 5 次失败后暂停 120 秒，避免压垮后端

### 前置条件

1. **安装 GBrain**（如果没有）：

   ```bash
   git clone https://github.com/garrytan/gbrain ~/.hermes-home/gbrain
   cd ~/.hermes-home/gbrain && bun install
   ~/.hermes-home/gbrain/gbrain init   # 创建 ~/brain（使用 PGLite）
   ```

2. **配置 Embedding Provider**（语义搜索必需）：

   GBrain 需要 embedding provider 来做向量搜索。你的环境已配置百炼：

   ```bash
   export BAILIAN_EMBEDDING_KEY=your-key
   export EMBEDDING_PROVIDER=bailian
   export BAILIAN_EMBEDDING_TEXT_MODEL=text-embedding-v4
   ```

   或任何 OpenAI 兼容端点：

   ```bash
   export OPENAI_API_KEY=your-key
   export EMBEDDING_PROVIDER=openai
   export EMBEDDING_MODEL=text-embedding-3-large
   ```

### 安装

```bash
hermes memory setup
# 选择 "gbrain"
```

或手动配置：

```bash
hermes config set memory.provider gbrain
```

### 配置项

| 环境变量 | 说明 | 默认值 |
|---------|------|--------|
| `BRAIN_DIR` | 本地 brain 目录 | `~/brain` |
| `GBRAIN_BRAIN_URL` | 远程 Supabase URL（优先于 brain_dir） | _(空)_ |
| `GBRAIN_API_KEY` | Supabase anon key（远程 brain 用） | _(空)_ |

也可通过 `$HERMES_HOME/gbrain_memory.json` 配置：

```json
{
  "brain_dir": "/Users/you/brain",
  "brain_url": "",
  "api_key": ""
}
```

### 工具说明

| 工具 | 说明 |
|------|------|
| `gbrain_profile` | 列出所有概念页（自动排除 session 日志） |
| `gbrain_search` | 语义搜索，返回相关性排序结果 |
| `gbrain_put` | 写入/更新记忆页面（slug + markdown 内容） |
| `gbrain_get` | 按 slug 读取指定页面 |

### 设计说明

- **`sync_turn` 不会自动抽取事实**——每轮都抽取会把 brain 灌满噪音。重要内容应由 Agent 主动调用 `gbrain_put` 存储。
- **`queue_prefetch`** 在每轮对话前运行后台搜索，实现快速召回。
- **Session 日志**（`sessions/*`）会自动从搜索和总览结果中过滤。
- **Embedding**：新页面需要 `gbrain embed <slug>` 才能被搜索到。批量导入后可运行 `gbrain embed --all`。

---

## License

MIT — use freely, modify freely.
