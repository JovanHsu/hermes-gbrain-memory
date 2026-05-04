"""GBrain memory plugin — MemoryProvider interface backed by Garry Tan's GBrain.

GBrain is a local-first personal knowledge brain with semantic search, built on
PGLite (SQLite-compatible) + pgvector. Zero subscription cost, full data ownership.

Config via environment variables:
  GBRAIN_BRAIN_DIR   — Brain directory (default: ~/brain)
  GBRAIN_BRAIN_URL   — Remote Supabase brain URL (overrides brain_dir)
  GBRAIN_API_KEY     — Supabase anon key (for remote brains)

Or via $HERMES_HOME/gbrain_memory.json:
  {"brain_dir": "/path/to/brain", "brain_url": "", "api_key": ""}

Tool schemas exposed to the agent:
  gbrain_profile  — List all stored pages (full dump, fast)
  gbrain_search  — Hybrid semantic search with RRF + query expansion
  gbrain_put     — Write/update a page (for explicit memory writes)
  gbrain_get     — Retrieve a specific page by slug
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from agent.memory_provider import MemoryProvider
from tools.registry import tool_error

logger = logging.getLogger(__name__)

# Circuit breaker
_BREAKER_THRESHOLD = 5
_BREAKER_COOLDOWN_SECS = 120

# Slug used for the agent's memory dump (profile export)
_PROFILE_SLUG = "_hermes_memory_profile"

# Tool schemas
PROFILE_SCHEMA = {
    "name": "gbrain_profile",
    "description": (
        "List all memories stored in GBrain. Fast, no LLM needed. "
        "Use this to get a full overview of what GBrain remembers."
    ),
    "parameters": {"type": "object", "properties": {}, "required": []},
}

SEARCH_SCHEMA = {
    "name": "gbrain_search",
    "description": (
        "Search GBrain memories by meaning. Uses hybrid search (RRF + query expansion) "
        "to find semantically relevant pages. Returns top results ranked by relevance score."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "What to search for."},
            "top_k": {"type": "integer", "description": "Max results (default: 5, max: 20)."},
        },
        "required": ["query"],
    },
}

PUT_SCHEMA = {
    "name": "gbrain_put",
    "description": (
        "Write or update a memory page in GBrain. Content is stored verbatim "
        "(no LLM extraction). Use for explicit user facts, preferences, or decisions."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "slug": {"type": "string", "description": "Unique page slug (use kebab-case, e.g. 'user-preferences')."},
            "content": {"type": "string", "description": "Markdown content to store."},
            "tag": {"type": "string", "description": "Optional tag to attach (e.g. 'preference', 'fact', 'context')."},
        },
        "required": ["slug", "content"],
    },
}

GET_SCHEMA = {
    "name": "gbrain_get",
    "description": "Retrieve a specific GBrain page by its slug.",
    "parameters": {
        "type": "object",
        "properties": {
            "slug": {"type": "string", "description": "Page slug."},
        },
        "required": ["slug"],
    },
}


def _get_gbrain_binary() -> Path:
    """Locate the gbrain binary."""
    candidates = [
        Path.home() / ".hermes-home" / "gbrain" / "gbrain",
        Path.home() / "gbrain" / "gbrain",
        Path("/usr/local/bin/gbrain"),
        Path("/usr/bin/gbrain"),
    ]
    for p in candidates:
        if p.exists():
            return p
    # Search PATH
    for d in os.environ.get("PATH", "").split(os.pathsep):
        p = Path(d) / "gbrain"
        if p.exists():
            return p
    raise RuntimeError("gbrain binary not found. Install from https://github.com/garrytan/gbrain")


def _run_gbrain(args: List[str], input_data: Optional[str] = None, timeout: int = 30) -> tuple[int, str, str]:
    """Run gbrain CLI and return (exit_code, stdout, stderr)."""
    gbrain_bin = _get_gbrain_binary()
    brain_dir = os.environ.get("GBRAIN_BRAIN_DIR") or os.environ.get("BRAIN_DIR") or str(Path.home() / "brain")

    env = os.environ.copy()
    env["BRAIN_DIR"] = brain_dir
    # Remove GBRAIN_BRAIN_DIR to avoid confusion — only BRAIN_DIR is recognized
    env.pop("GBRAIN_BRAIN_DIR", None)
    # gbrain wrapper script requires OPENCLAW_WORKSPACE
    env.setdefault("OPENCLAW_WORKSPACE", str(Path.home() / ".hermes-home" / "gbrain"))
    # Load Bailian embedding config from env file if not already in environment
    _ensure_bailian_env(env)

    try:
        result = subprocess.run(
            [str(gbrain_bin)] + args,
            capture_output=True,
            text=True,
            timeout=timeout,
            input=input_data,
            env=env,
        )
        return result.returncode, result.stdout, result.stderr
    except subprocess.TimeoutExpired:
        return -1, "", f"Command timed out after {timeout}s"


def _ensure_bailian_env(env: dict) -> None:
    """Inject Bailian embedding env vars from ~/.env/hermes-evolution.zsh if not already set."""
    if env.get("EMBEDDING_PROVIDER"):
        return  # already set
    env_path = Path.home() / ".env" / "hermes-evolution.zsh"
    if not env_path.exists():
        return
    try:
        for line in env_path.read_text().splitlines():
            line = line.strip()
            if line.startswith("export "):
                parts = line[7:].strip()
                if "=" in parts:
                    key, val = parts.split("=", 1)
                    val = val.strip('"').strip("'")
                    if key.startswith("EMBEDDING") or key.startswith("BAILIAN") or key.startswith("OPENCLAW"):
                        env.setdefault(key, val)
    except Exception:
        pass


def _load_config() -> dict:
    """Load config from env vars with $HERMES_HOME/gbrain_memory.json overrides."""
    from hermes_constants import get_hermes_home

    config = {
        "brain_dir": os.environ.get("GBRAIN_BRAIN_DIR") or os.environ.get("BRAIN_DIR") or str(Path.home() / "brain"),
        "brain_url": os.environ.get("GBRAIN_BRAIN_URL") or "",
        "api_key": os.environ.get("GBRAIN_API_KEY") or "",
    }

    config_path = Path(get_hermes_home()) / "gbrain_memory.json"
    if config_path.exists():
        try:
            file_cfg = json.loads(config_path.read_text(encoding="utf-8"))
            config.update({k: v for k, v in file_cfg.items() if v is not None and v != ""})
        except Exception:
            pass

    return config


class GBrainMemoryProvider(MemoryProvider):
    """GBrain-backed persistent memory for Hermes Agent."""

    def __init__(self):
        self._config: dict = {}
        self._prefetch_result = ""
        self._prefetch_lock = threading.Lock()
        self._prefetch_thread: Optional[threading.Thread] = None
        self._sync_thread: Optional[threading.Thread] = None
        self._consecutive_failures = 0
        self._breaker_open_until = 0.0
        self._gbrain_bin: Optional[Path] = None
        self._profile_cache = ""
        self._profile_cache_time = 0.0
        self._profile_cache_ttl = 60.0  # cache profile for 60s

    @property
    def name(self) -> str:
        return "gbrain"

    def is_available(self) -> bool:
        try:
            self._gbrain_bin = _get_gbrain_binary()
            brain_dir = os.environ.get("GBRAIN_BRAIN_DIR") or os.environ.get("BRAIN_DIR") or str(Path.home() / "brain")
            return Path(brain_dir).exists()
        except RuntimeError:
            return False

    def get_config_schema(self) -> List[Dict[str, Any]]:
        return [
            {
                "key": "brain_dir",
                "description": "Local brain directory",
                "default": str(Path.home() / "brain"),
                "url": "https://github.com/garrytan/gbrain",
            },
            {
                "key": "brain_url",
                "description": "Remote Supabase brain URL (leave empty for local)",
                "secret": False,
                "default": "",
            },
        ]

    def save_config(self, values: Dict[str, Any], hermes_home: str) -> None:
        config_path = Path(hermes_home) / "gbrain_memory.json"
        existing = {}
        if config_path.exists():
            try:
                existing = json.loads(config_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        existing.update(values)
        config_path.write_text(json.dumps(existing, indent=2))

    def _is_breaker_open(self) -> bool:
        if self._consecutive_failures < _BREAKER_THRESHOLD:
            return False
        if self._breaker_open_until <= 0:
            return False
        if time.monotonic() >= self._breaker_open_until:
            self._consecutive_failures = 0
            return False
        return True

    def _record_success(self) -> None:
        self._consecutive_failures = 0

    def _record_failure(self) -> None:
        self._consecutive_failures += 1
        if self._consecutive_failures >= _BREAKER_THRESHOLD:
            self._breaker_open_until = time.monotonic() + _BREAKER_COOLDOWN_SECS
            logger.warning(
                "GBrain circuit breaker tripped after %d failures. Pausing for %ds.",
                self._consecutive_failures, _BREAKER_COOLDOWN_SECS,
            )

    def initialize(self, session_id: str, **kwargs) -> None:
        self._config = _load_config()
        if not self._gbrain_bin:
            self._gbrain_bin = _get_gbrain_binary()
        brain_dir = self._config.get("brain_dir") or str(Path.home() / "brain")
        os.environ["BRAIN_DIR"] = brain_dir
        os.environ.pop("GBRAIN_BRAIN_DIR", None)
        os.environ.setdefault("OPENCLAW_WORKSPACE", str(Path.home() / ".hermes-home" / "gbrain"))
        logger.debug("GBrain memory initialized, brain_dir=%s", brain_dir)

    def system_prompt_block(self) -> str:
        return (
            "# GBrain Memory\n"
            "Active. GBrain is a local-first semantic memory bank. "
            "Use gbrain_search to find relevant memories, gbrain_put to store facts, "
            "gbrain_profile for a full dump."
        )

    def prefetch(self, query: str, *, session_id: str = "") -> str:
        if self._prefetch_thread and self._prefetch_thread.is_alive():
            self._prefetch_thread.join(timeout=3.0)
        with self._prefetch_lock:
            result = self._prefetch_result
            self._prefetch_result = ""
        if not result:
            return ""
        return f"## GBrain Memory\n{result}"

    def queue_prefetch(self, query: str, *, session_id: str = "") -> None:
        if self._is_breaker_open():
            return

        def _run():
            try:
                code, stdout, stderr = _run_gbrain(
                    ["query", query, "--no-expand"],
                    timeout=30,
                )
                if code != 0:
                    logger.debug("GBrain prefetch failed: %s", stderr)
                    self._record_failure()
                    return
                lines = []
                for line in stdout.strip().split("\n"):
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        if line.startswith("["):
                            brace_end = line.index("]")
                            rest = line[brace_end + 1:].strip()
                            if rest.startswith("--"):
                                rest = rest[1:].strip()
                            parts = rest.split(" -- ", 1)
                            slug = parts[0].strip() if parts else ""
                            text = parts[1].strip() if len(parts) > 1 else rest
                        else:
                            parts = line.split(" -- ", 1)
                            slug = parts[0].strip() if parts else ""
                            text = parts[1].strip() if len(parts) > 1 else line
                        # Filter session logs
                        if slug.startswith("sessions/") or slug.startswith("---"):
                            continue
                        if not text.strip():
                            continue
                        if text:
                            lines.append(f"- [{slug}] {text[:200]}")
                    except Exception:
                        continue
                if lines:
                    with self._prefetch_lock:
                        self._prefetch_result = "\n".join(lines[:5])
                self._record_success()
            except Exception as e:
                logger.debug("GBrain prefetch error: %s", e)
                self._record_failure()

        self._prefetch_thread = threading.Thread(target=_run, daemon=True, name="gbrain-prefetch")
        self._prefetch_thread.start()

    def sync_turn(self, user_content: str, assistant_content: str, *, session_id: str = "") -> None:
        if self._is_breaker_open():
            return

        # For gbrain, we skip automatic extraction of every turn — it would flood
        # the brain with noise. Instead we rely on the user explicitly calling
        # gbrain_put via the tool schema, or the agent proactively storing insights.
        # The profile cache is invalidated so the next gbrain_profile gets fresh data.
        def _sync():
            try:
                self._profile_cache = ""
                self._profile_cache_time = 0.0
                self._record_success()
            except Exception as e:
                logger.debug("GBrain sync error: %s", e)
                self._record_failure()

        if self._sync_thread and self._sync_thread.is_alive():
            self._sync_thread.join(timeout=5.0)
        self._sync_thread = threading.Thread(target=_sync, daemon=True, name="gbrain-sync")
        self._sync_thread.start()

    def get_tool_schemas(self) -> List[Dict[str, Any]]:
        return [PROFILE_SCHEMA, SEARCH_SCHEMA, PUT_SCHEMA, GET_SCHEMA]

    def handle_tool_call(self, tool_name: str, args: Dict[str, Any], **kwargs) -> str:
        if self._is_breaker_open():
            return json.dumps({
                "error": "GBrain temporarily unavailable (multiple consecutive failures). Will retry automatically."
            })

        try:
            if tool_name == "gbrain_profile":
                return self._handle_profile()
            elif tool_name == "gbrain_search":
                return self._handle_search(args)
            elif tool_name == "gbrain_put":
                return self._handle_put(args)
            elif tool_name == "gbrain_get":
                return self._handle_get(args)
            else:
                return tool_error(f"Unknown tool: {tool_name}")
        except Exception as e:
            self._record_failure()
            return tool_error(f"GBrain error: {e}")

    def _handle_profile(self) -> str:
        now = time.monotonic()
        if self._profile_cache and (now - self._profile_cache_time) < self._profile_cache_ttl:
            return json.dumps({"result": self._profile_cache, "cached": True})

        # Fetch concept pages only (skip session logs and system entries)
        code, stdout, stderr = _run_gbrain(["list", "--type", "concept", "--json"], timeout=15)
        if code != 0:
            self._record_failure()
            return tool_error(f"Failed to list memories: {stderr}")

        try:
            lines = []
            for line in stdout.strip().split("\n"):
                if not line:
                    continue
                parts = line.split("\t", 3)
                if len(parts) >= 3:
                    slug = parts[0]
                    ptype = parts[1] if len(parts) > 1 else ""
                    # Try to get page content for a summary
                    c, out, err = _run_gbrain(["get", slug], timeout=10)
                    if c == 0:
                        content = out.strip()
                        # Truncate long content
                        if len(content) > 500:
                            content = content[:500] + "..."
                        lines.append(f"## {slug}\n{content}\n")
                    else:
                        lines.append(f"## {slug}\n(type: {ptype})")
            result = "\n".join(lines) if lines else "No memories stored yet."
            self._profile_cache = result
            self._profile_cache_time = now
            self._record_success()
            return json.dumps({"result": result, "count": len(lines), "type": "concept"})
        except Exception as e:
            self._record_failure()
            return tool_error(f"Failed to format profile: {e}")

    def _handle_search(self, args: Dict[str, Any]) -> str:
        query = args.get("query", "")
        if not query:
            return tool_error("Missing required parameter: query")
        top_k = min(int(args.get("top_k", 5)), 20)

        code, stdout, stderr = _run_gbrain(["query", query, "--no-expand"], timeout=30)
        if code != 0:
            self._record_failure()
            return tool_error(f"Search failed: {stderr}")

        try:
            data = json.loads(stdout)
            results = data if isinstance(data, list) else []
            items = []
            for item in results[:top_k]:
                score = 0.0
                slug = ""
                text = ""
                if isinstance(item, (list, tuple)):
                    score = float(item[0]) if len(item) > 0 else 0.0
                    rest = item[1] if len(item) > 1 else ""
                    parts = rest.split(" -- ", 1)
                    slug = parts[0] if len(parts) > 0 else ""
                    text = parts[1] if len(parts) > 1 else rest
                elif isinstance(item, dict):
                    score = float(item.get("score", 0))
                    slug = item.get("slug", "")
                    text = item.get("text", "") or item.get("content", "")
                items.append({"slug": slug, "score": round(score, 4), "text": text.strip()[:300]})
            if not items:
                return json.dumps({"results": [], "count": 0, "query": query})
            self._record_success()
            return json.dumps({"results": items, "count": len(items), "query": query})
        except json.JSONDecodeError:
            # Fallback: parse text format "[score] slug -- text"
            items = []
            for line in stdout.strip().split("\n"):
                line = line.strip()
                if not line:
                    continue
                # Format: "[score] slug -- text" or "slug -- text"
                try:
                    if line.startswith("["):
                        brace_end = line.index("]")
                        score = float(line[1:brace_end])
                        rest = line[brace_end + 1:].strip()
                        if rest.startswith("--"):
                            rest = rest[1:].strip()
                        parts = rest.split(" -- ", 1)
                        slug = parts[0].strip() if parts else ""
                        text = parts[1].strip() if len(parts) > 1 else rest
                    else:
                        score = 0.0
                        parts = line.split(" -- ", 1)
                        slug = parts[0].strip() if parts else ""
                        text = parts[1].strip() if len(parts) > 1 else ""
                    # Filter out session logs — they are noise for memory recall
                    if slug.startswith("sessions/"):
                        continue
                    if slug.startswith("---"):
                        continue
                    if not text.strip():
                        continue
                    if slug:
                        items.append({"slug": slug, "score": round(score, 4), "text": text[:300]})
                except Exception:
                    continue
            if not items:
                return json.dumps({"results": [], "count": 0, "query": query})
            self._record_success()
            return json.dumps({"results": items, "count": len(items), "query": query})
        except Exception as e:
            self._record_failure()
            return tool_error(f"Failed to parse search results: {e}")

    def _handle_put(self, args: Dict[str, Any]) -> str:
        slug = args.get("slug", "")
        content = args.get("content", "")
        tag = args.get("tag", "")

        if not slug or not content:
            return tool_error("Missing required parameters: slug and content")

        # gbrain put reads content from stdin
        # Prepend tag as a comment if provided
        if tag:
            content = f"<!-- tag: {tag} -->\n\n{content}"

        # slug cannot have spaces, use kebab-case
        slug = slug.lower().replace(" ", "-")[:64]

        code, stdout, stderr = _run_gbrain(["put", slug], input_data=content, timeout=15)
        if code != 0:
            self._record_failure()
            return tool_error(f"Failed to write page: {stderr}")

        # Invalidate profile cache
        self._profile_cache = ""
        self._profile_cache_time = 0.0
        self._record_success()
        return json.dumps({"result": f"Page '{slug}' saved.", "slug": slug})

    def _handle_get(self, args: Dict[str, Any]) -> str:
        slug = args.get("slug", "")
        if not slug:
            return tool_error("Missing required parameter: slug")

        code, stdout, stderr = _run_gbrain(["get", slug], timeout=10)
        if code != 0:
            return tool_error(f"Page not found: {slug}")
        self._record_success()
        return json.dumps({"slug": slug, "content": stdout.strip()})

    def shutdown(self) -> None:
        for t in (self._prefetch_thread, self._sync_thread):
            if t and t.is_alive():
                t.join(timeout=5.0)


def register(ctx) -> None:
    """Register GBrain as a memory provider plugin."""
    from hermes_cli.config import get_hermes_home

    # Auto-detect brain directory and set env var if not set
    config = _load_config()
    brain_dir = config.get("brain_dir") or os.environ.get("BRAIN_DIR")
    if brain_dir:
        os.environ.setdefault("BRAIN_DIR", brain_dir)
