"""
Conversation History Service — ARHIA v11.1
Persists multi-turn conversation context per student_id in PostgreSQL.

Schema:
    conversation_history (
        id          BIGSERIAL PRIMARY KEY,
        student_id  TEXT NOT NULL,
        session_id  TEXT NOT NULL,
        role        TEXT NOT NULL,          -- 'user' | 'assistant' | 'tool'
        content     TEXT NOT NULL,
        tool_name   TEXT,                   -- populated when role='tool'
        branch      TEXT,                   -- A/B/C model branch used
        created_at  TIMESTAMPTZ DEFAULT NOW()
    )

    CREATE INDEX idx_ch_student_session ON conversation_history (student_id, session_id, created_at);
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from datetime import datetime, timezone
from typing import List, Optional

try:
    import asyncpg
    _ASYNCPG_AVAILABLE = True
except ImportError:
    _ASYNCPG_AVAILABLE = False

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# DDL — run once on startup
# ---------------------------------------------------------------------------
_DDL = """
CREATE TABLE IF NOT EXISTS conversation_history (
    id          BIGSERIAL PRIMARY KEY,
    student_id  TEXT NOT NULL,
    session_id  TEXT NOT NULL,
    role        TEXT NOT NULL,
    content     TEXT NOT NULL,
    tool_name   TEXT,
    branch      TEXT,
    created_at  TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_ch_student_session
    ON conversation_history (student_id, session_id, created_at);
"""

# ---------------------------------------------------------------------------
# In-memory fallback (used when PG_DSN not configured or asyncpg unavailable)
# ---------------------------------------------------------------------------
_memory_store: dict[str, list[dict]] = {}
_memory_lock = asyncio.Lock()

MAX_TURNS_IN_CONTEXT = 20  # last N turns sent back to LLM


# ---------------------------------------------------------------------------
# Main service
# ---------------------------------------------------------------------------
class ConversationHistoryService:
    """
    Persist and retrieve multi-turn conversation history scoped to
    (student_id, session_id).

    Falls back to in-memory storage if PostgreSQL is unavailable so the
    app keeps running in DEBUG / test environments.
    """

    def __init__(self, pg_dsn: Optional[str] = None):
        self._pg_dsn = pg_dsn
        self._pool: Optional[object] = None  # asyncpg.Pool
        self._use_pg = bool(pg_dsn and _ASYNCPG_AVAILABLE)

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    async def initialize(self) -> None:
        """Create DB pool and run DDL migration."""
        if not self._use_pg:
            logger.warning(
                "ConversationHistoryService: PostgreSQL not available — "
                "falling back to in-memory store (data not durable)."
            )
            return

        try:
            import asyncpg  # noqa: F811
            self._pool = await asyncpg.create_pool(self._pg_dsn, min_size=2, max_size=10)
            async with self._pool.acquire() as conn:
                await conn.execute(_DDL)
            logger.info("ConversationHistoryService: PostgreSQL ready.")
        except Exception as exc:
            logger.error("ConversationHistoryService: PG init failed — %s", exc)
            self._use_pg = False

    async def close(self) -> None:
        if self._pool:
            await self._pool.close()

    # ------------------------------------------------------------------
    # Write
    # ------------------------------------------------------------------
    async def append(
        self,
        student_id: str,
        session_id: str,
        role: str,
        content: str,
        tool_name: Optional[str] = None,
        branch: Optional[str] = None,
    ) -> None:
        """Append a single message to the conversation history."""
        if self._use_pg and self._pool:
            await self._pg_append(student_id, session_id, role, content, tool_name, branch)
        else:
            await self._mem_append(student_id, session_id, role, content, tool_name, branch)

    async def _pg_append(
        self,
        student_id: str,
        session_id: str,
        role: str,
        content: str,
        tool_name: Optional[str],
        branch: Optional[str],
    ) -> None:
        sql = """
            INSERT INTO conversation_history
                (student_id, session_id, role, content, tool_name, branch)
            VALUES ($1, $2, $3, $4, $5, $6)
        """
        async with self._pool.acquire() as conn:
            await conn.execute(sql, student_id, session_id, role, content, tool_name, branch)

    async def _mem_append(
        self,
        student_id: str,
        session_id: str,
        role: str,
        content: str,
        tool_name: Optional[str],
        branch: Optional[str],
    ) -> None:
        key = f"{student_id}:{session_id}"
        async with _memory_lock:
            if key not in _memory_store:
                _memory_store[key] = []
            _memory_store[key].append(
                {
                    "role": role,
                    "content": content,
                    "tool_name": tool_name,
                    "branch": branch,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                }
            )

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------
    async def get_context(
        self,
        student_id: str,
        session_id: str,
        max_turns: int = MAX_TURNS_IN_CONTEXT,
    ) -> List[dict]:
        """
        Return the last `max_turns` messages formatted as OpenAI-style
        message dicts: [{"role": "user"|"assistant"|"tool", "content": "..."}]
        """
        if self._use_pg and self._pool:
            return await self._pg_get_context(student_id, session_id, max_turns)
        return await self._mem_get_context(student_id, session_id, max_turns)

    async def _pg_get_context(
        self, student_id: str, session_id: str, max_turns: int
    ) -> List[dict]:
        sql = """
            SELECT role, content, tool_name
            FROM conversation_history
            WHERE student_id = $1 AND session_id = $2
            ORDER BY created_at DESC
            LIMIT $3
        """
        async with self._pool.acquire() as conn:
            rows = await conn.fetch(sql, student_id, session_id, max_turns)
        # rows come newest-first; reverse for chronological order
        messages = []
        for row in reversed(rows):
            msg: dict = {"role": row["role"], "content": row["content"]}
            if row["tool_name"]:
                msg["tool_name"] = row["tool_name"]
            messages.append(msg)
        return messages

    async def _mem_get_context(
        self, student_id: str, session_id: str, max_turns: int
    ) -> List[dict]:
        key = f"{student_id}:{session_id}"
        async with _memory_lock:
            entries = _memory_store.get(key, [])
            recent = entries[-max_turns:] if len(entries) > max_turns else entries[:]
        messages = []
        for e in recent:
            msg: dict = {"role": e["role"], "content": e["content"]}
            if e.get("tool_name"):
                msg["tool_name"] = e["tool_name"]
            messages.append(msg)
        return messages

    # ------------------------------------------------------------------
    # Session management
    # ------------------------------------------------------------------
    async def list_sessions(self, student_id: str) -> List[str]:
        """Return all session_ids for a given student."""
        if self._use_pg and self._pool:
            sql = """
                SELECT DISTINCT session_id
                FROM conversation_history
                WHERE student_id = $1
                ORDER BY session_id
            """
            async with self._pool.acquire() as conn:
                rows = await conn.fetch(sql, student_id)
            return [r["session_id"] for r in rows]

        async with _memory_lock:
            prefix = f"{student_id}:"
            return [k[len(prefix):] for k in _memory_store if k.startswith(prefix)]

    async def clear_session(self, student_id: str, session_id: str) -> int:
        """Delete all messages in a session. Returns rows deleted."""
        if self._use_pg and self._pool:
            sql = """
                DELETE FROM conversation_history
                WHERE student_id = $1 AND session_id = $2
            """
            async with self._pool.acquire() as conn:
                result = await conn.execute(sql, student_id, session_id)
            # result is e.g. "DELETE 5"
            return int(result.split()[-1]) if result else 0

        key = f"{student_id}:{session_id}"
        async with _memory_lock:
            deleted = len(_memory_store.pop(key, []))
        return deleted

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def new_session_id(student_id: str) -> str:
        """
        Generate a short deterministic session prefix + timestamp so sessions
        are sortable and loosely tied to the student.
        """
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        prefix = hashlib.md5(student_id.encode()).hexdigest()[:6]
        return f"{prefix}-{ts}"


# ---------------------------------------------------------------------------
# Module-level singleton (initialised in main.py lifespan)
# ---------------------------------------------------------------------------
_history_service: Optional[ConversationHistoryService] = None


def get_history_service() -> ConversationHistoryService:
    global _history_service
    if _history_service is None:
        # Lazy init with empty PG DSN → in-memory fallback
        _history_service = ConversationHistoryService()
    return _history_service


def init_history_service(pg_dsn: Optional[str]) -> ConversationHistoryService:
    global _history_service
    _history_service = ConversationHistoryService(pg_dsn=pg_dsn)
    return _history_service
