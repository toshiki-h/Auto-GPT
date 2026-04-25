"""Domain dataclasses shared across modules."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional


STATUS_DRAFT = "draft"
STATUS_PENDING = "pending"
STATUS_POSTED = "posted"
STATUS_FAILED = "failed"
STATUS_CANCELLED = "cancelled"

SOURCE_THEME = "theme"
SOURCE_URL = "url"
SOURCE_LONGFORM = "longform"
SOURCE_PERSONA = "persona"
SOURCE_MANUAL = "manual"


@dataclass
class ThreadItem:
    text: str
    media_paths: list[Path] = field(default_factory=list)


@dataclass
class Post:
    """A row in the posts table, used for both drafts and scheduled posts."""

    id: int
    thread_group_id: Optional[str]
    position: int
    text: str
    media_paths: list[str]
    status: str
    scheduled_at: Optional[datetime]
    posted_tweet_id: Optional[str]
    posted_at: Optional[datetime]
    error: Optional[str]
    source_kind: Optional[str]
    source_meta: dict
    created_at: datetime


@dataclass
class Persona:
    name: str
    description: str = ""
    tone: str = ""
    audience: str = ""
    topics: list[str] = field(default_factory=list)
    constraints: list[str] = field(default_factory=list)
    language: str = "ja"
