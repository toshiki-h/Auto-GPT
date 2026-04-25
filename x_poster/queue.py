"""SQLite-backed queue of drafts and scheduled posts."""

from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator, Optional

from x_poster.models import (
    Post,
    STATUS_CANCELLED,
    STATUS_DRAFT,
    STATUS_FAILED,
    STATUS_PENDING,
    STATUS_POSTED,
    ThreadItem,
)


SCHEMA = """
CREATE TABLE IF NOT EXISTS posts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  thread_group_id TEXT,
  position INTEGER NOT NULL DEFAULT 0,
  text TEXT NOT NULL,
  media_paths TEXT NOT NULL DEFAULT '[]',
  status TEXT NOT NULL,
  scheduled_at TEXT,
  posted_tweet_id TEXT,
  posted_at TEXT,
  error TEXT,
  source_kind TEXT,
  source_meta TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_posts_due ON posts (status, scheduled_at);
CREATE INDEX IF NOT EXISTS idx_posts_drafts ON posts (status, created_at);
CREATE INDEX IF NOT EXISTS idx_posts_thread ON posts (thread_group_id, position);
"""


def _to_iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


def _from_iso(s: Optional[str]) -> Optional[datetime]:
    if not s:
        return None
    return datetime.fromisoformat(s)


def _row_to_post(row: sqlite3.Row) -> Post:
    return Post(
        id=row["id"],
        thread_group_id=row["thread_group_id"],
        position=row["position"],
        text=row["text"],
        media_paths=json.loads(row["media_paths"] or "[]"),
        status=row["status"],
        scheduled_at=_from_iso(row["scheduled_at"]),
        posted_tweet_id=row["posted_tweet_id"],
        posted_at=_from_iso(row["posted_at"]),
        error=row["error"],
        source_kind=row["source_kind"],
        source_meta=json.loads(row["source_meta"] or "{}"),
        created_at=_from_iso(row["created_at"]),  # type: ignore[arg-type]
    )


class Queue:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    # ---- create ----

    def save_draft(
        self,
        text: str,
        media_paths: list[str] | None = None,
        source_kind: Optional[str] = None,
        source_meta: Optional[dict] = None,
        thread_group_id: Optional[str] = None,
        position: int = 0,
    ) -> int:
        now = _to_iso(datetime.now(timezone.utc))
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO posts (
                    thread_group_id, position, text, media_paths,
                    status, source_kind, source_meta, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    thread_group_id,
                    position,
                    text,
                    json.dumps(media_paths or []),
                    STATUS_DRAFT,
                    source_kind,
                    json.dumps(source_meta or {}, ensure_ascii=False),
                    now,
                ),
            )
            return int(cur.lastrowid)

    def save_thread_draft(
        self,
        items: list[ThreadItem],
        source_kind: Optional[str] = None,
        source_meta: Optional[dict] = None,
    ) -> str:
        if not items:
            raise ValueError("Thread must contain at least one item")
        thread_group_id = uuid.uuid4().hex
        for index, item in enumerate(items):
            self.save_draft(
                text=item.text,
                media_paths=[str(p) for p in item.media_paths],
                source_kind=source_kind,
                source_meta=source_meta,
                thread_group_id=thread_group_id,
                position=index,
            )
        return thread_group_id

    # ---- read ----

    def get(self, post_id: int) -> Optional[Post]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM posts WHERE id = ?", (post_id,)
            ).fetchone()
            return _row_to_post(row) if row else None

    def get_thread(self, thread_group_id: str) -> list[Post]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM posts WHERE thread_group_id = ? ORDER BY position ASC",
                (thread_group_id,),
            ).fetchall()
            return [_row_to_post(r) for r in rows]

    def list_drafts(self) -> list[Post]:
        return self._list_by_status(STATUS_DRAFT)

    def list_pending(self) -> list[Post]:
        return self._list_by_status(STATUS_PENDING)

    def list_all(self, status: Optional[str] = None) -> list[Post]:
        if status:
            return self._list_by_status(status)
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM posts ORDER BY created_at DESC"
            ).fetchall()
            return [_row_to_post(r) for r in rows]

    def _list_by_status(self, status: str) -> list[Post]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM posts WHERE status = ? "
                "ORDER BY thread_group_id IS NULL DESC, "
                "thread_group_id, position, created_at",
                (status,),
            ).fetchall()
            return [_row_to_post(r) for r in rows]

    def fetch_due(self, now: datetime) -> list[Post]:
        now_iso = _to_iso(now)
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM posts
                WHERE status = ? AND scheduled_at IS NOT NULL AND scheduled_at <= ?
                ORDER BY thread_group_id, position, scheduled_at
                """,
                (STATUS_PENDING, now_iso),
            ).fetchall()
            return [_row_to_post(r) for r in rows]

    def recent_posted_texts(self, days: int = 7) -> list[str]:
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT text FROM posts WHERE status = ? AND posted_at >= ? "
                "ORDER BY posted_at DESC",
                (STATUS_POSTED, _to_iso(cutoff)),
            ).fetchall()
            return [r["text"] for r in rows]

    # ---- update ----

    def update_text(self, post_id: int, new_text: str) -> None:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE posts SET text = ? WHERE id = ? AND status = ?",
                (new_text, post_id, STATUS_DRAFT),
            )
            if cur.rowcount == 0:
                raise LookupError(
                    f"Draft id={post_id} not found (only drafts can be edited)"
                )

    def approve(self, post_id: int, scheduled_at: Optional[datetime]) -> list[Post]:
        """Move a draft to pending status. If part of a thread, all siblings
        are approved together with the same scheduled_at. Returns the affected
        rows in position order."""
        post = self.get(post_id)
        if post is None:
            raise LookupError(f"Post id={post_id} not found")
        if post.status != STATUS_DRAFT:
            raise ValueError(
                f"Post id={post_id} is not a draft (status={post.status})"
            )
        when = scheduled_at or datetime.now(timezone.utc)
        when_iso = _to_iso(when)
        with self._connect() as conn:
            if post.thread_group_id:
                conn.execute(
                    "UPDATE posts SET status = ?, scheduled_at = ? "
                    "WHERE thread_group_id = ? AND status = ?",
                    (STATUS_PENDING, when_iso, post.thread_group_id, STATUS_DRAFT),
                )
                rows = conn.execute(
                    "SELECT * FROM posts WHERE thread_group_id = ? "
                    "ORDER BY position ASC",
                    (post.thread_group_id,),
                ).fetchall()
            else:
                conn.execute(
                    "UPDATE posts SET status = ?, scheduled_at = ? WHERE id = ?",
                    (STATUS_PENDING, when_iso, post_id),
                )
                rows = conn.execute(
                    "SELECT * FROM posts WHERE id = ?", (post_id,)
                ).fetchall()
            return [_row_to_post(r) for r in rows]

    def reject(self, post_id: int) -> None:
        post = self.get(post_id)
        if post is None:
            raise LookupError(f"Post id={post_id} not found")
        if post.status != STATUS_DRAFT:
            raise ValueError(
                f"Post id={post_id} is not a draft (status={post.status})"
            )
        with self._connect() as conn:
            if post.thread_group_id:
                conn.execute(
                    "UPDATE posts SET status = ? "
                    "WHERE thread_group_id = ? AND status = ?",
                    (STATUS_CANCELLED, post.thread_group_id, STATUS_DRAFT),
                )
            else:
                conn.execute(
                    "UPDATE posts SET status = ? WHERE id = ?",
                    (STATUS_CANCELLED, post_id),
                )

    def cancel(self, post_id: int) -> None:
        post = self.get(post_id)
        if post is None:
            raise LookupError(f"Post id={post_id} not found")
        if post.status != STATUS_PENDING:
            raise ValueError(
                f"Post id={post_id} is not pending (status={post.status})"
            )
        with self._connect() as conn:
            if post.thread_group_id:
                conn.execute(
                    "UPDATE posts SET status = ? "
                    "WHERE thread_group_id = ? AND status = ?",
                    (STATUS_CANCELLED, post.thread_group_id, STATUS_PENDING),
                )
            else:
                conn.execute(
                    "UPDATE posts SET status = ? WHERE id = ?",
                    (STATUS_CANCELLED, post_id),
                )

    def mark_posted(self, post_id: int, tweet_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE posts SET status = ?, posted_tweet_id = ?, posted_at = ?, "
                "error = NULL WHERE id = ?",
                (
                    STATUS_POSTED,
                    tweet_id,
                    _to_iso(datetime.now(timezone.utc)),
                    post_id,
                ),
            )

    def mark_failed(self, post_id: int, error: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE posts SET status = ?, error = ? WHERE id = ?",
                (STATUS_FAILED, error, post_id),
            )
