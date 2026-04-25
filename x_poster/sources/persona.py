"""Generate a draft tweet from a persona configuration (cron-friendly)."""

from __future__ import annotations

from pathlib import Path

import yaml

from x_poster.generator import TweetGenerator
from x_poster.models import Persona, SOURCE_PERSONA
from x_poster.queue import Queue


def load_persona(personas_dir: Path, name: str) -> Persona:
    candidate = Path(personas_dir) / f"{name}.yaml"
    if not candidate.is_file():
        candidate = Path(personas_dir) / f"{name}.yml"
    if not candidate.is_file():
        raise FileNotFoundError(
            f"Persona '{name}' not found in {personas_dir} (expected {name}.yaml)"
        )
    data = yaml.safe_load(candidate.read_text(encoding="utf-8")) or {}
    return Persona(
        name=data.get("name") or name,
        description=data.get("description", "") or "",
        tone=data.get("tone", "") or "",
        audience=data.get("audience", "") or "",
        topics=list(data.get("topics") or []),
        constraints=list(data.get("constraints") or []),
        language=data.get("language", "ja") or "ja",
    )


def generate_from_persona(
    persona_name: str,
    personas_dir: Path,
    generator: TweetGenerator,
    queue: Queue,
) -> int:
    persona = load_persona(personas_dir, persona_name)
    recent = queue.recent_posted_texts(days=7)
    brief = (
        "Choose one specific topic that fits this persona and write a single tweet. "
        "Pick something that is concrete enough to be informative on its own."
    )
    text = generator.generate_single(
        brief=brief,
        persona=persona,
        recent_posts=recent,
    )
    return queue.save_draft(
        text=text,
        source_kind=SOURCE_PERSONA,
        source_meta={"persona": persona.name},
    )
