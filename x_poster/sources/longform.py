"""Generate a thread draft from a long-form text/markdown file."""

from __future__ import annotations

from pathlib import Path

from x_poster.generator import TweetGenerator
from x_poster.models import SOURCE_LONGFORM, ThreadItem
from x_poster.queue import Queue


def generate_thread_from_longform(
    path: Path,
    generator: TweetGenerator,
    queue: Queue,
    max_tweets: int = 10,
) -> str:
    path = Path(path)
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        raise ValueError(f"Long-form file is empty: {path}")
    brief = (
        "Convert the following document into a coherent X thread. "
        "Preserve the key claims and supporting evidence; drop tangents.\n\n"
        f"Document:\n{text}"
    )
    tweets = generator.generate_thread(
        brief=brief, max_tweets=max_tweets
    )
    items = [ThreadItem(text=t, media_paths=[]) for t in tweets]
    return queue.save_thread_draft(
        items=items,
        source_kind=SOURCE_LONGFORM,
        source_meta={"path": str(path)},
    )
