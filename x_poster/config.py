"""Environment-driven configuration for x_poster."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


_X_REQUIRED = (
    "X_API_KEY",
    "X_API_SECRET",
    "X_ACCESS_TOKEN",
    "X_ACCESS_TOKEN_SECRET",
)
_ANTHROPIC_REQUIRED = ("ANTHROPIC_API_KEY",)


class ConfigError(RuntimeError):
    """Raised when required configuration values are missing."""


@dataclass(frozen=True)
class XCredentials:
    api_key: str
    api_secret: str
    access_token: str
    access_token_secret: str


@dataclass(frozen=True)
class ClaudeCredentials:
    api_key: str
    model: str


@dataclass(frozen=True)
class Settings:
    x: XCredentials
    claude: ClaudeCredentials
    db_path: Path
    personas_dir: Path


def _ensure_env_loaded() -> None:
    load_dotenv(override=False)


def _require(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise ConfigError(f"Environment variable {name} is required but not set")
    return value


def load_x_credentials() -> XCredentials:
    _ensure_env_loaded()
    missing = [name for name in _X_REQUIRED if not os.environ.get(name)]
    if missing:
        raise ConfigError(
            "Missing X API credentials in environment: " + ", ".join(missing)
        )
    return XCredentials(
        api_key=os.environ["X_API_KEY"],
        api_secret=os.environ["X_API_SECRET"],
        access_token=os.environ["X_ACCESS_TOKEN"],
        access_token_secret=os.environ["X_ACCESS_TOKEN_SECRET"],
    )


def load_claude_credentials() -> ClaudeCredentials:
    _ensure_env_loaded()
    missing = [name for name in _ANTHROPIC_REQUIRED if not os.environ.get(name)]
    if missing:
        raise ConfigError(
            "Missing Claude credentials in environment: " + ", ".join(missing)
        )
    return ClaudeCredentials(
        api_key=os.environ["ANTHROPIC_API_KEY"],
        model=os.environ.get("X_POSTER_CLAUDE_MODEL", "claude-opus-4-7"),
    )


def db_path() -> Path:
    _ensure_env_loaded()
    return Path(os.environ.get("X_POSTER_DB_PATH", "./x_poster.db")).expanduser()


def personas_dir() -> Path:
    _ensure_env_loaded()
    explicit = os.environ.get("X_POSTER_PERSONAS_DIR")
    if explicit:
        return Path(explicit).expanduser()
    return Path(__file__).resolve().parent / "personas"


def load_settings() -> Settings:
    return Settings(
        x=load_x_credentials(),
        claude=load_claude_credentials(),
        db_path=db_path(),
        personas_dir=personas_dir(),
    )
