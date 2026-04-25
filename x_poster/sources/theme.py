"""Generate a draft tweet from a freeform theme/keyword."""

from __future__ import annotations

from x_poster.generator import TweetGenerator
from x_poster.models import SOURCE_THEME
from x_poster.queue import Queue


def generate_from_theme(
    theme: str,
    generator: TweetGenerator,
    queue: Queue,
) -> int:
    if not theme.strip():
        raise ValueError("Theme must not be empty")
    text = generator.generate_single(brief=theme.strip())
    return queue.save_draft(
        text=text,
        source_kind=SOURCE_THEME,
        source_meta={"theme": theme.strip()},
    )
