"""Tweet content generation via Claude API with prompt caching."""

from __future__ import annotations

import logging
from typing import Optional

import anthropic
from pydantic import BaseModel, Field

from x_poster.config import ClaudeCredentials
from x_poster.models import Persona


log = logging.getLogger(__name__)


X_TWEET_CHAR_LIMIT = 280
DEFAULT_MAX_TOKENS = 4096
MAX_RETRIES = 2


COMMON_SYSTEM_INSTRUCTIONS = """You are an expert social media writer drafting posts for X (Twitter).

Hard constraints — every tweet must satisfy these:
1. 280 characters or fewer (counted as Unicode code points; Japanese full-width characters count as 1 each).
2. Plain text only — no markdown bold/italic, no code fences. Hashtags (#tag) and mentions (@handle) are allowed.
3. At most 2 hashtags per tweet.
4. At most 1 URL per tweet.
5. No invented facts. If you are not certain, omit the claim.
6. No filler phrases like "Excited to share..." or "Check this out!".
7. Output strictly matches the JSON schema you are given. No extra prose, no preamble.

Style guidance:
- Lead with the most informative sentence.
- Prefer concrete numbers and specifics over generic adjectives.
- For threads, each tweet must stand on its own as a coherent unit while connecting to the next.
"""


class SingleTweetOutput(BaseModel):
    text: str = Field(description="The tweet body, 280 characters or fewer.")


class ThreadOutput(BaseModel):
    tweets: list[str] = Field(
        description="Ordered list of tweet bodies forming a thread; each 280 chars or fewer."
    )


class GenerationError(RuntimeError):
    pass


def _persona_block(persona: Optional[Persona]) -> str:
    if persona is None:
        return "No persona is configured. Use a neutral, professional voice."
    lines = [f"Persona: {persona.name}"]
    if persona.description:
        lines.append(f"Description: {persona.description}")
    if persona.tone:
        lines.append(f"Tone: {persona.tone}")
    if persona.audience:
        lines.append(f"Audience: {persona.audience}")
    if persona.topics:
        lines.append("Preferred topics:\n- " + "\n- ".join(persona.topics))
    if persona.constraints:
        lines.append("Persona constraints:\n- " + "\n- ".join(persona.constraints))
    if persona.language:
        lines.append(f"Output language: {persona.language}")
    return "\n".join(lines)


def _validate_lengths(texts: list[str]) -> Optional[str]:
    for i, t in enumerate(texts):
        if len(t) > X_TWEET_CHAR_LIMIT:
            return (
                f"Tweet #{i + 1} is {len(t)} characters "
                f"(limit {X_TWEET_CHAR_LIMIT}): {t[:60]}..."
            )
        if not t.strip():
            return f"Tweet #{i + 1} is empty"
    return None


class TweetGenerator:
    def __init__(
        self,
        creds: ClaudeCredentials,
        client: Optional[anthropic.Anthropic] = None,
    ):
        self._model = creds.model
        self._client = client or anthropic.Anthropic(api_key=creds.api_key)

    def _system_blocks(self, persona: Optional[Persona]) -> list[dict]:
        return [
            {"type": "text", "text": COMMON_SYSTEM_INSTRUCTIONS},
            {
                "type": "text",
                "text": _persona_block(persona),
                "cache_control": {"type": "ephemeral"},
            },
        ]

    def generate_single(
        self,
        brief: str,
        persona: Optional[Persona] = None,
        recent_posts: Optional[list[str]] = None,
    ) -> str:
        user_text = _build_single_user_message(brief, recent_posts)
        last_error: Optional[str] = None

        for attempt in range(MAX_RETRIES + 1):
            response = self._client.messages.parse(
                model=self._model,
                max_tokens=DEFAULT_MAX_TOKENS,
                thinking={"type": "adaptive"},
                output_config={"effort": "medium"},
                system=self._system_blocks(persona),
                messages=[{
                    "role": "user",
                    "content": user_text + (
                        f"\n\nRevise: {last_error}" if last_error else ""
                    ),
                }],
                output_format=SingleTweetOutput,
            )
            tweet = response.parsed_output.text.strip()
            err = _validate_lengths([tweet])
            if err is None:
                return tweet
            log.warning("Generated tweet failed validation (attempt %d): %s", attempt + 1, err)
            last_error = err

        raise GenerationError(
            f"Failed to generate a valid tweet after {MAX_RETRIES + 1} attempts: {last_error}"
        )

    def generate_thread(
        self,
        brief: str,
        persona: Optional[Persona] = None,
        max_tweets: int = 10,
        recent_posts: Optional[list[str]] = None,
    ) -> list[str]:
        user_text = _build_thread_user_message(brief, max_tweets, recent_posts)
        last_error: Optional[str] = None

        for attempt in range(MAX_RETRIES + 1):
            response = self._client.messages.parse(
                model=self._model,
                max_tokens=DEFAULT_MAX_TOKENS * 2,
                thinking={"type": "adaptive"},
                output_config={"effort": "medium"},
                system=self._system_blocks(persona),
                messages=[{
                    "role": "user",
                    "content": user_text + (
                        f"\n\nRevise: {last_error}" if last_error else ""
                    ),
                }],
                output_format=ThreadOutput,
            )
            tweets = [t.strip() for t in response.parsed_output.tweets]
            tweets = [t for t in tweets if t]
            if not tweets:
                last_error = "Returned an empty thread"
                continue
            if len(tweets) > max_tweets:
                tweets = tweets[:max_tweets]
            err = _validate_lengths(tweets)
            if err is None:
                return tweets
            log.warning("Generated thread failed validation (attempt %d): %s", attempt + 1, err)
            last_error = err

        raise GenerationError(
            f"Failed to generate a valid thread after {MAX_RETRIES + 1} attempts: {last_error}"
        )


def _format_recent(recent_posts: Optional[list[str]]) -> str:
    if not recent_posts:
        return ""
    sample = recent_posts[:10]
    formatted = "\n".join(f"- {t}" for t in sample)
    return (
        "\n\nRecently posted (do not repeat these topics or angles):\n" + formatted
    )


def _build_single_user_message(brief: str, recent: Optional[list[str]]) -> str:
    return (
        f"Brief:\n{brief}\n\n"
        "Write one tweet that is informative, specific, and self-contained."
        + _format_recent(recent)
    )


def _build_thread_user_message(
    brief: str, max_tweets: int, recent: Optional[list[str]]
) -> str:
    return (
        f"Brief:\n{brief}\n\n"
        f"Write a coherent thread of up to {max_tweets} tweets. "
        "The first tweet must hook the reader; each subsequent tweet should add new "
        "information rather than restating the previous one."
        + _format_recent(recent)
    )
