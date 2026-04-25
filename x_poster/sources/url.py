"""Generate a draft tweet by summarizing an article at a URL."""

from __future__ import annotations

from typing import Optional

import requests
import trafilatura

from x_poster.generator import TweetGenerator
from x_poster.models import SOURCE_URL
from x_poster.queue import Queue


ARTICLE_BODY_CHAR_LIMIT = 3000
HTTP_TIMEOUT_SECONDS = 15


def fetch_article(url: str) -> tuple[Optional[str], str]:
    """Return (title, body_text). Raises on fetch/extract failure."""
    response = requests.get(
        url,
        timeout=HTTP_TIMEOUT_SECONDS,
        headers={"User-Agent": "x_poster/0.1 (+https://example.invalid)"},
    )
    response.raise_for_status()
    extracted = trafilatura.extract(
        response.text,
        include_comments=False,
        include_tables=False,
        with_metadata=True,
        output_format="json",
    )
    if not extracted:
        raise ValueError(f"Could not extract article body from {url}")
    import json

    data = json.loads(extracted)
    body = (data.get("text") or "").strip()
    if len(body) < 100:
        raise ValueError(
            f"Extracted body from {url} is too short ({len(body)} chars)"
        )
    title = data.get("title")
    return title, body[:ARTICLE_BODY_CHAR_LIMIT]


def generate_from_url(
    url: str,
    generator: TweetGenerator,
    queue: Queue,
) -> int:
    title, body = fetch_article(url)
    brief_lines = [f"Source URL: {url}"]
    if title:
        brief_lines.append(f"Title: {title}")
    brief_lines.append("Article excerpt:")
    brief_lines.append(body)
    brief_lines.append(
        "\nWrite a tweet that summarizes the most newsworthy point of the article. "
        "Do not include the URL in the tweet body unless it is essential."
    )
    text = generator.generate_single(brief="\n".join(brief_lines))
    return queue.save_draft(
        text=text,
        source_kind=SOURCE_URL,
        source_meta={"url": url, "title": title},
    )
