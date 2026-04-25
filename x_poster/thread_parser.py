"""Parse a thread file into ThreadItem entries.

Format: tweets are separated by one or more blank lines. Optional media for a
tweet is declared on a line of the form `[media: path1, path2]`.
"""

from __future__ import annotations

import re
from pathlib import Path

from x_poster.models import ThreadItem


_MEDIA_RE = re.compile(r"^\s*\[media:\s*(.+?)\s*\]\s*$")


def parse_thread_text(text: str) -> list[ThreadItem]:
    items: list[ThreadItem] = []
    blocks = re.split(r"\n\s*\n+", text.strip("\n"))
    for block in blocks:
        if not block.strip():
            continue
        lines = block.splitlines()
        media: list[Path] = []
        body_lines: list[str] = []
        for line in lines:
            m = _MEDIA_RE.match(line)
            if m:
                paths = [p.strip() for p in m.group(1).split(",") if p.strip()]
                media.extend(Path(p) for p in paths)
            else:
                body_lines.append(line)
        body = "\n".join(body_lines).strip()
        if not body and not media:
            continue
        items.append(ThreadItem(text=body, media_paths=media))
    if not items:
        raise ValueError("Thread file produced no tweets")
    return items


def parse_thread_file(path: Path) -> list[ThreadItem]:
    return parse_thread_text(Path(path).read_text(encoding="utf-8"))
