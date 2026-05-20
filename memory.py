"""
memory.py — per-user RAG memory backed by SQLite + sentence-transformers.

Each row in `memories` belongs to exactly one user_id. All retrieval is filtered
WHERE user_id = ?, so users cannot see each other's data.

For >10K memories per user, swap SQLite → pgvector or MongoDB Atlas Vector.
"""

import sqlite3
from pathlib import Path

import numpy as np
from sentence_transformers import SentenceTransformer

EMBED_MODEL = "all-MiniLM-L6-v2"  # 384-d, 80MB, runs on CPU
EMBED_DIM = 384

_model: SentenceTransformer | None = None


def _get_model() -> SentenceTransformer:
    global _model
    if _model is None:
        _model = SentenceTransformer(EMBED_MODEL)
    return _model


def embed(text: str) -> np.ndarray:
    """Returns a (384,) float32 numpy array, L2-normalized for cosine sim."""
    vec = _get_model().encode(text, normalize_embeddings=True)
    return vec.astype(np.float32)


class Memory:
    """Per-user RAG store on SQLite. Init once, reuse the same instance."""

    def __init__(self, db_path: str = "memory.db"):
        self.path = Path(db_path)
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self._init_schema()

    def _init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS memories (
              id INTEGER PRIMARY KEY,
              user_id INTEGER NOT NULL,
              text TEXT NOT NULL,
              embedding BLOB NOT NULL,
              created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_user ON memories(user_id);
            """
        )
        self.conn.commit()

    def remember(self, user_id: int, text: str) -> None:
        """Store a new memory for this user."""
        vec = embed(text)
        self.conn.execute(
            "INSERT INTO memories (user_id, text, embedding) VALUES (?, ?, ?)",
            (user_id, text, vec.tobytes()),
        )
        self.conn.commit()

    def recall(self, user_id: int, query: str, top_k: int = 5) -> list[str]:
        """Retrieve top-k memories for THIS user only. Returns text only, sorted by similarity."""
        rows = self.conn.execute(
            "SELECT text, embedding FROM memories WHERE user_id = ?", (user_id,)
        ).fetchall()
        if not rows:
            return []
        q_vec = embed(query)
        scored = []
        for text, emb_bytes in rows:
            mem_vec = np.frombuffer(emb_bytes, dtype=np.float32)
            sim = float(np.dot(q_vec, mem_vec))  # cosine since both are L2-normalized
            scored.append((sim, text))
        scored.sort(reverse=True)
        return [text for _, text in scored[:top_k]]

    def forget_user(self, user_id: int) -> int:
        """Delete all memories for one user. Returns count deleted."""
        cur = self.conn.execute("DELETE FROM memories WHERE user_id = ?", (user_id,))
        self.conn.commit()
        return cur.rowcount

    def stats(self) -> dict:
        total = self.conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
        users = self.conn.execute("SELECT COUNT(DISTINCT user_id) FROM memories").fetchone()[0]
        return {"total_memories": total, "distinct_users": users}
