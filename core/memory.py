"""
NOVA Memory System — Persistent storage using SQLite.
Stores conversations, preferences, workflows, action logs, and learned facts.
Provides memory summary injection and semantic search across all stored data.
"""

import json
import sqlite3
import logging
from datetime import datetime, timedelta
from typing import Optional
from pathlib import Path

from core.config import Config

logger = logging.getLogger("nova.memory")


class MemorySystem:
    """
    Persistent memory system for NOVA.
    Uses SQLite for reliable, file-based storage.
    Includes learned facts, cross-session memory, and auto-cleanup.
    """

    def __init__(self, db_path: str = None):
        self._db_path = db_path or Config.MEMORY_DB_PATH
        self._conn: Optional[sqlite3.Connection] = None
        self._llm = None
        self._init_db()

    def set_llm(self, llm):
        """Provide LLM instance to generate embeddings."""
        self._llm = llm

    def _init_db(self):
        """Initialize database and create tables."""
        self._conn = sqlite3.connect(self._db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")

        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT,
                tool_calls TEXT,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS preferences (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS workflows (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                trigger_phrase TEXT NOT NULL,
                steps TEXT NOT NULL,
                success_count INTEGER DEFAULT 1,
                last_used DATETIME DEFAULT CURRENT_TIMESTAMP,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS action_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                action TEXT NOT NULL,
                params TEXT,
                result TEXT,
                success BOOLEAN NOT NULL DEFAULT 1,
                error_message TEXT,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS facts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL DEFAULT 'general',
                key TEXT NOT NULL,
                value TEXT NOT NULL,
                source TEXT DEFAULT 'user',
                confidence REAL DEFAULT 1.0,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(category, key)
            );

            CREATE INDEX IF NOT EXISTS idx_conversations_session
                ON conversations(session_id);
            CREATE INDEX IF NOT EXISTS idx_conversations_timestamp
                ON conversations(timestamp);
            CREATE INDEX IF NOT EXISTS idx_action_log_timestamp
                ON action_log(timestamp);
            CREATE INDEX IF NOT EXISTS idx_facts_category
                ON facts(category);
        """)
        
        # Add embedding column if it doesn't exist (migration)
        try:
            self._conn.execute("ALTER TABLE workflows ADD COLUMN embedding TEXT;")
        except sqlite3.OperationalError:
            pass

        self._conn.commit()
        logger.info(f"Memory database initialized at {self._db_path}")

    # ─── Conversations ────────────────────────────────────────

    def store_conversation(self, session_id: str, role: str, content: str,
                           tool_calls: list = None):
        """Store a conversation message."""
        self._conn.execute(
            "INSERT INTO conversations (session_id, role, content, tool_calls) VALUES (?, ?, ?, ?)",
            (session_id, role, content, json.dumps(tool_calls) if tool_calls else None)
        )
        self._conn.commit()

    def get_recent_context(self, session_id: str, n: int = None) -> list[dict]:
        """Get the last N conversation messages for context injection."""
        n = n or Config.MAX_CONTEXT_MESSAGES
        rows = self._conn.execute(
            """SELECT role, content, tool_calls FROM conversations
               WHERE session_id = ?
               ORDER BY timestamp DESC LIMIT ?""",
            (session_id, n)
        ).fetchall()

        messages = []
        for row in reversed(rows):  # Reverse to get chronological order
            msg = {"role": row["role"], "content": row["content"]}
            if row["tool_calls"]:
                msg["tool_calls"] = json.loads(row["tool_calls"])
            messages.append(msg)
        return messages

    def get_conversation_count(self, session_id: str) -> int:
        """Get the number of messages in a session."""
        row = self._conn.execute(
            "SELECT COUNT(*) as cnt FROM conversations WHERE session_id = ?",
            (session_id,)
        ).fetchone()
        return row["cnt"] if row else 0

    # ─── Facts (Learned Knowledge) ────────────────────────────

    def store_fact(self, category: str, key: str, value: str,
                   source: str = "user", confidence: float = 1.0):
        """
        Store or update a fact about the user or the world.
        Categories: personal, preference, habit, schedule, technical, general
        """
        self._conn.execute(
            """INSERT INTO facts (category, key, value, source, confidence, updated_at)
               VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
               ON CONFLICT(category, key) DO UPDATE SET
                   value=excluded.value,
                   source=excluded.source,
                   confidence=excluded.confidence,
                   updated_at=CURRENT_TIMESTAMP""",
            (category.lower(), key.lower(), value, source, confidence)
        )
        self._conn.commit()
        logger.info(f"Stored fact: [{category}] {key} = {value}")

    def get_facts(self, category: str = None) -> list[dict]:
        """Get all facts, optionally filtered by category."""
        if category:
            rows = self._conn.execute(
                "SELECT * FROM facts WHERE category = ? ORDER BY updated_at DESC",
                (category.lower(),)
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM facts ORDER BY category, updated_at DESC"
            ).fetchall()

        return [{
            "id": row["id"],
            "category": row["category"],
            "key": row["key"],
            "value": row["value"],
            "source": row["source"],
            "confidence": row["confidence"],
            "updated_at": row["updated_at"],
        } for row in rows]

    def get_fact(self, key: str, category: str = None) -> Optional[str]:
        """Get a specific fact value by key."""
        if category:
            row = self._conn.execute(
                "SELECT value FROM facts WHERE key = ? AND category = ?",
                (key.lower(), category.lower())
            ).fetchone()
        else:
            row = self._conn.execute(
                "SELECT value FROM facts WHERE key = ? ORDER BY confidence DESC LIMIT 1",
                (key.lower(),)
            ).fetchone()
        return row["value"] if row else None

    def delete_fact(self, key: str, category: str = None):
        """Delete a specific fact."""
        if category:
            self._conn.execute(
                "DELETE FROM facts WHERE key = ? AND category = ?",
                (key.lower(), category.lower())
            )
        else:
            self._conn.execute(
                "DELETE FROM facts WHERE key = ?",
                (key.lower(),)
            )
        self._conn.commit()
        logger.info(f"Deleted fact: {key}")

    def get_memory_summary(self) -> str:
        """
        Build a formatted summary of everything NOVA knows about the user.
        This gets injected into the system prompt for context.
        """
        facts = self.get_facts()
        prefs = self.get_all_preferences()

        if not facts and not prefs:
            return ""

        parts = []

        if facts:
            parts.append("What I know about the user:")
            by_category: dict[str, list] = {}
            for f in facts:
                by_category.setdefault(f["category"], []).append(f)

            for cat, items in sorted(by_category.items()):
                parts.append(f"  [{cat.title()}]")
                for item in items:
                    parts.append(f"    - {item['key']}: {item['value']}")

        if prefs:
            parts.append("  [Preferences]")
            for k, v in prefs.items():
                parts.append(f"    - {k}: {v}")

        return "\n".join(parts)

    def search_memory(self, query: str, limit: int = 10) -> list[dict]:
        """
        Search across conversations, facts, and preferences for matching content.
        Uses keyword matching (vector search available if embeddings exist).
        """
        results = []
        words = query.lower().split()

        # Search facts
        facts = self.get_facts()
        for f in facts:
            text = f"{f['key']} {f['value']}".lower()
            score = sum(1 for w in words if w in text)
            if score > 0:
                results.append({
                    "type": "fact",
                    "content": f"{f['key']}: {f['value']}",
                    "category": f["category"],
                    "score": score / len(words),
                })

        # Search recent conversations
        rows = self._conn.execute(
            "SELECT role, content, timestamp FROM conversations "
            "WHERE content IS NOT NULL ORDER BY timestamp DESC LIMIT 100"
        ).fetchall()

        for row in rows:
            content = (row["content"] or "").lower()
            score = sum(1 for w in words if w in content)
            if score > 0:
                results.append({
                    "type": "conversation",
                    "content": row["content"][:200],
                    "role": row["role"],
                    "timestamp": row["timestamp"],
                    "score": score / len(words),
                })

        # Sort by score descending
        results.sort(key=lambda r: r["score"], reverse=True)
        return results[:limit]

    # ─── Preferences ──────────────────────────────────────────

    def store_preference(self, key: str, value: str):
        """Store or update a user preference."""
        self._conn.execute(
            """INSERT INTO preferences (key, value, updated_at)
               VALUES (?, ?, CURRENT_TIMESTAMP)
               ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=CURRENT_TIMESTAMP""",
            (key, value)
        )
        self._conn.commit()
        logger.info(f"Stored preference: {key}")

    def get_preference(self, key: str, default: str = None) -> Optional[str]:
        """Get a user preference value."""
        row = self._conn.execute(
            "SELECT value FROM preferences WHERE key = ?", (key,)
        ).fetchone()
        return row["value"] if row else default

    def get_all_preferences(self) -> dict[str, str]:
        """Get all stored preferences."""
        rows = self._conn.execute("SELECT key, value FROM preferences").fetchall()
        return {row["key"]: row["value"] for row in rows}

    # ─── Workflows ────────────────────────────────────────────

    def store_workflow(self, trigger_phrase: str, steps: list[dict]):
        """Store a successful task workflow for future reuse."""
        embedding_json = None
        if self._llm:
            vec = self._llm.get_embedding(trigger_phrase)
            if vec:
                embedding_json = json.dumps(vec)

        self._conn.execute(
            "INSERT INTO workflows (trigger_phrase, steps, embedding) VALUES (?, ?, ?)",
            (trigger_phrase, json.dumps(steps), embedding_json)
        )
        self._conn.commit()
        logger.info(f"Stored workflow: {trigger_phrase}")

    def _cosine_sim(self, v1: list[float], v2: list[float]) -> float:
        dot = sum(a * b for a, b in zip(v1, v2))
        norm1 = sum(a * a for a in v1) ** 0.5
        norm2 = sum(b * b for b in v2) ** 0.5
        if norm1 == 0 or norm2 == 0: return 0
        return dot / (norm1 * norm2)

    def find_similar_workflow(self, query: str) -> Optional[dict]:
        """Find a workflow that matches the query using vector embeddings or keyword fallback."""
        vec = None
        if self._llm:
            vec = self._llm.get_embedding(query)

        rows = self._conn.execute(
            "SELECT * FROM workflows ORDER BY success_count DESC, last_used DESC"
        ).fetchall()

        best_match = None
        best_score = 0.0

        for row in rows:
            score = 0.0
            if vec and row.keys() and "embedding" in row.keys() and row["embedding"]:
                try:
                    stored_vec = json.loads(row["embedding"])
                    score = self._cosine_sim(vec, stored_vec)
                except Exception:
                    pass
            else:
                # Keyword matching
                words = query.lower().split()
                if words:
                    trigger = row["trigger_phrase"].lower()
                    matches = sum(1 for word in words if word in trigger)
                    score = matches / float(len(words))

            if score > best_score:
                best_score = score
                best_match = row

        threshold = 0.75 if vec else 0.5
        if best_match and best_score >= threshold:
            return {
                "id": best_match["id"],
                "trigger": best_match["trigger_phrase"],
                "steps": json.loads(best_match["steps"]),
                "success_count": best_match["success_count"],
            }
        return None

    def increment_workflow_usage(self, workflow_id: int):
        """Increment the success count and update last used time."""
        self._conn.execute(
            """UPDATE workflows SET success_count = success_count + 1,
               last_used = CURRENT_TIMESTAMP WHERE id = ?""",
            (workflow_id,)
        )
        self._conn.commit()

    # ─── Action Log ───────────────────────────────────────────

    def log_action(self, action: str, params: dict = None, result: str = None,
                   success: bool = True, error_message: str = None):
        """Log an executed action."""
        self._conn.execute(
            """INSERT INTO action_log (action, params, result, success, error_message)
               VALUES (?, ?, ?, ?, ?)""",
            (action, json.dumps(params) if params else None, result, success, error_message)
        )
        self._conn.commit()

        try:
            log_dir = Config.LOGS_DIR
            log_dir.mkdir(parents=True, exist_ok=True)
            log_entry = {
                "timestamp": datetime.now().isoformat(),
                "action": action,
                "params": params,
                "result": result,
                "success": success,
                "error_message": error_message
            }
            with open(log_dir / "action_log.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(log_entry) + "\n")
        except Exception as e:
            logger.error(f"Failed to write structured log: {e}")

    def get_recent_actions(self, n: int = 20) -> list[dict]:
        """Get the most recent action log entries."""
        rows = self._conn.execute(
            "SELECT * FROM action_log ORDER BY timestamp DESC LIMIT ?", (n,)
        ).fetchall()

        return [{
            "id": row["id"],
            "action": row["action"],
            "params": json.loads(row["params"]) if row["params"] else None,
            "result": row["result"],
            "success": bool(row["success"]),
            "error": row["error_message"],
            "timestamp": row["timestamp"],
        } for row in rows]

    def get_action_stats(self) -> dict:
        """Get summary statistics of actions."""
        total = self._conn.execute("SELECT COUNT(*) FROM action_log").fetchone()[0]
        success = self._conn.execute(
            "SELECT COUNT(*) FROM action_log WHERE success = 1"
        ).fetchone()[0]
        return {
            "total_actions": total,
            "successful": success,
            "failed": total - success,
            "success_rate": (success / total * 100) if total > 0 else 0,
        }

    # ─── Maintenance ──────────────────────────────────────────

    def cleanup_old_conversations(self, days: int = None):
        """Remove conversations older than the retention period."""
        days = days or getattr(Config, "MEMORY_RETENTION_DAYS", 30)
        cutoff = (datetime.now() - timedelta(days=days)).isoformat()
        cursor = self._conn.execute(
            "DELETE FROM conversations WHERE timestamp < ?", (cutoff,)
        )
        deleted = cursor.rowcount
        self._conn.commit()
        if deleted > 0:
            logger.info(f"Cleaned up {deleted} old conversation messages (>{days} days)")

    # ─── Utilities ────────────────────────────────────────────

    def close(self):
        """Close the database connection."""
        if self._conn:
            self._conn.close()
            self._conn = None
            logger.info("Memory database closed")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
