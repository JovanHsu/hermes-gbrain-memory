# GBrain 记忆插件

> Hermes Agent 的 GBrain 记忆插件——本地优先、无订阅、数据完全自主。

[English](README.md)

## 简介

本插件将 [Garry Tan 的 GBrain](https://github.com/garrytan/gbrain) 作为 Hermes Agent 的后端记忆存储。GBrain 是本地优先的个人知识大脑，基于 PGLite + pgvector 构建——无需订阅、无云端依赖。

## 前置条件

### 1. 安装 GBrain

```bash
git clone https://github.com/garrytan/gbrain ~/.hermes-home/gbrain
cd ~/.hermes-home/gbrain && bun install
~/.hermes-home/gbrain/gbrain init   # 创建 ~/brain（使用 PGLite）
```

### 2. 配置 Embedding Provider

语义搜索需要 embedding provider，任何 OpenAI 兼容端点均可。

**百炼（阿里云）：**
```bash
export BAILIAN_EMBEDDING_KEY=your-key
export EMBEDDING_PROVIDER=bailian
export BAILIAN_EMBEDDING_TEXT_MODEL=text-embedding-v4
export BAILIAN_EMBEDDING_URL=https://dashscope.aliyuncs.com/api/v1/services/embeddings/text-embedding/text-embedding
```

**OpenAI：**
```bash
export OPENAI_API_KEY=***
export EMBEDDING_PROVIDER=openai
export EMBEDDING_MODEL=text-embedding-3-large
```

> **注意：** 插件会自动从 `~/.env/hermes-evolution.zsh` 读取 embedding 环境变量（由 `.zshrc` 自动加载），配置一次即可，无需每次手动 export。

## 安装

```bash
hermes memory setup
# 选择 "gbrain"
```

或手动配置：
```bash
hermes config set memory.provider gbrain
```

## 配置项

环境变量或 `$HERMES_HOME/gbrain_memory.json`：

| 键 | 默认值 | 说明 |
|----|--------|------|
| `BRAIN_DIR` | `~/brain` | 本地 brain 目录 |
| `GBRAIN_BRAIN_URL` | _(空)_ | 远程 Supabase URL（优先于 brain_dir） |
| `GBRAIN_API_KEY` | _(空)_ | Supabase anon key（远程 brain 用） |

## 工具说明

| 工具 | 说明 |
|------|------|
| `gbrain_profile` | 列出所有概念页（自动排除 session 日志） |
| `gbrain_search` | 语义搜索，返回相关性排序结果 |
| `gbrain_put` | 写入/更新记忆页面（slug + markdown 内容） |
| `gbrain_get` | 按 slug 读取指定页面 |

## 会话导入

将 Hermes 历史会话导入 GBrain，实现持久记忆：

```bash
# 全量导入
python3 ~/.hermes/scripts/session-to-gbrain.py

# 预览模式（查看将导入哪些会话）
python3 ~/.hermes/scripts/session-to-gbrain.py --dry-run
```

导入脚本功能：
- 扫描 `~/.hermes/sessions/` 下的 session JSON 文件
- 过滤噪音（临时会话、工具调用输出、上下文压缩标记）
- 通过 MD5 校验去重（记录保存在 `~/.hermes-home/gbrain/export-history/`）
- 自动对新导入的 session 执行 `gbrain embed`

设置 cron 每 5 分钟增量导入：
```bash
hermes cron create --name session-to-gbrain --schedule "5m" \
  --prompt "source ~/.env/hermes-evolution.zsh && python3 ~/.hermes/scripts/session-to-gbrain.py"
```

## 设计说明

- **`sync_turn` 不会自动抽取事实**——每轮都抽取会把 brain 灌满噪音。重要内容应由 Agent 主动调用 `gbrain_put` 存储。
- **`queue_prefetch`** 在每轮对话前运行后台搜索，实现快速召回。
- **Session 日志**（`sessions/*`）会自动从搜索和总览结果中过滤。
- **Embedding 配置自动注入**：插件在运行 gbrain 子进程时自动注入 `EMBEDDING_PROVIDER` / `BAILIAN_EMBEDDING_KEY` 等环境变量，无需手动 source。
- **百炼 API 分批修复**：gbrain 默认 batch 为 100 条，百炼限制最多 10 条，已修复为按 10 条分批发送。

## 开源许可

MIT
