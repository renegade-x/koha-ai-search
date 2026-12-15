"""Configuration loading.

Non-secret settings come from a YAML file (config/default.yaml by default).
Secrets come only from environment variables and are read through get_secret(),
which fails fast with a clear message when a required variable is missing.
"""

from __future__ import annotations

import copy
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "default.yaml"

# Names of every secret the application may read. Used for log redaction too.
SECRET_ENV_NAMES = ("QUERY_HASH_SALT", "AI_API_KEY", "FLASK_SECRET_KEY", "REVIEWER_TOKEN")


class ConfigError(RuntimeError):
    """Raised when configuration is missing or invalid."""


class MissingSecretError(ConfigError):
    """Raised when a required environment variable is not set."""


def get_secret(name: str, required: bool = True) -> str:
    """Return a secret from the environment.

    Raises MissingSecretError (naming the variable, never a value) if it is required
    and missing or empty.
    """
    value = os.environ.get(name, "")
    if required and not value:
        raise MissingSecretError(
            f"Environment variable {name} is not set. Copy .env.example to .env "
            f"or export {name} before starting."
        )
    return value


def load_dotenv_file(path: Path | None = None) -> None:
    """Load KEY=VALUE lines from a .env file into os.environ (existing values win).

    A tiny loader so we do not need an extra dependency. Lines starting with # are
    ignored. Values are never printed.
    """
    env_path = path or PROJECT_ROOT / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of base with override merged in (nested dicts merged key by key)."""
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


@dataclass(frozen=True)
class Settings:
    """Typed read-only view over the merged configuration dictionary."""

    raw: dict[str, Any]
    root: Path

    def get(self, dotted: str) -> Any:
        """Read a value by dotted path, for example settings.get("ai.timeout_ms")."""
        node: Any = self.raw
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                raise ConfigError(f"Missing config key: {dotted}")
            node = node[part]
        return node

    def path(self, dotted: str) -> Path:
        """Resolve a configured path relative to the project root."""
        value = Path(str(self.get(dotted)))
        return value if value.is_absolute() else self.root / value

    def with_overrides(self, overrides: dict[str, Any]) -> Settings:
        """Return new Settings with nested overrides applied (used by tests and the CLI)."""
        return Settings(raw=deep_merge(self.raw, overrides), root=self.root)


def load_settings(
    path: Path | None = None,
    overrides: dict[str, Any] | None = None,
    root: Path | None = None,
) -> Settings:
    """Load YAML settings. KOHASEARCH_CONFIG may point to another file."""
    env_path = os.environ.get("KOHASEARCH_CONFIG", "")
    config_path = path or (Path(env_path) if env_path else DEFAULT_CONFIG_PATH)
    if not config_path.exists():
        raise ConfigError(f"Config file not found: {config_path}")
    with config_path.open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    settings = Settings(raw=data, root=root or PROJECT_ROOT)
    if overrides:
        settings = settings.with_overrides(overrides)
    _check(settings)
    return settings


def _check(settings: Settings) -> None:
    """Fail fast on obviously invalid values."""
    high = float(settings.get("uncertainty.sim_threshold_high"))
    low = float(settings.get("uncertainty.sim_threshold_low"))
    if not -1.0 <= low <= high <= 1.0:
        raise ConfigError(
            "Thresholds must satisfy -1 <= sim_threshold_low <= sim_threshold_high <= 1"
        )
    if int(settings.get("ai.timeout_ms")) <= 0:
        raise ConfigError("ai.timeout_ms must be positive")
    if int(settings.get("fusion.k")) <= 0:
        raise ConfigError("fusion.k must be positive")
    if settings.get("search.hybrid_lexical_stream") not in ("A", "B"):
        raise ConfigError("search.hybrid_lexical_stream must be A or B")
