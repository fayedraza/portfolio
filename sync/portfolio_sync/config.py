"""Configuration: secrets from the environment (.env locally), Notion IDs from config/notion.yaml."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from dotenv import load_dotenv

DEFAULT_CONFIG_PATH = "config/notion.yaml"
DEFAULT_STATE_PATH = ".notion-sync/state.json"
DEFAULT_MODEL = "claude-opus-5-5"
DEFAULT_NOTION_VERSION = "2025-09-03"
TARGET_FIELDS = ("home_page", "projects_page", "gallery_data_source", "career_data_source")
OPTIONAL_TARGET_FIELDS = ("research_page",)
_ID_RE = re.compile(r"^[0-9a-f]{32}$")


class ConfigError(Exception):
    """Configuration is missing or malformed."""


def normalize_id(value) -> str:
    """Accept dashed/undashed UUIDs and the MCP 'collection://' form."""
    text = str(value or "").strip().lower()
    if text.startswith("collection://"):
        text = text[len("collection://"):]
    return text.replace("-", "")


@dataclass(frozen=True)
class Target:
    name: str
    home_page: str
    projects_page: str
    gallery_data_source: str
    career_data_source: str
    research_page: str = ""

    @property
    def home_url(self) -> str:
        return f"https://www.notion.so/{self.home_page}"


@dataclass
class Settings:
    repo_root: Path
    notion_api_version: str
    model: str
    targets: dict[str, Target]
    allowed: dict[str, list[str]]
    token: str | None
    state_path: Path
    config_path: Path = field(default=Path(DEFAULT_CONFIG_PATH))

    def target(self, name: str) -> Target:
        if name not in self.targets:
            known = ", ".join(sorted(self.targets)) or "none"
            raise ConfigError(f"unknown target '{name}' (configured: {known})")
        target = self.targets[name]
        for f in TARGET_FIELDS:
            value = getattr(target, f)
            hint = f"set targets.{name}.{f} in {self.config_path.name} or NOTION_{name.upper()}_{f.upper()}"
            if not value:
                raise ConfigError(f"target '{name}' has no {f}: {hint}")
            if not _ID_RE.match(value):
                raise ConfigError(f"target '{name}' {f} '{value}' is not a Notion ID: {hint}")
        for f in OPTIONAL_TARGET_FIELDS:
            value = getattr(target, f)
            if value and not _ID_RE.match(value):
                hint = f"set targets.{name}.{f} in {self.config_path.name} or NOTION_{name.upper()}_{f.upper()}"
                raise ConfigError(f"target '{name}' {f} '{value}' is not a Notion ID: {hint}")
        return target


def load_settings(repo_root: Path | None = None) -> Settings:
    root = Path(repo_root or Path.cwd()).resolve()
    load_dotenv(root / ".env", override=False)

    config_path = root / os.environ.get("NOTION_SYNC_CONFIG", DEFAULT_CONFIG_PATH)
    if not config_path.is_file():
        raise ConfigError(f"config file not found: {config_path}")
    try:
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"{config_path}: invalid YAML: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"{config_path}: expected a mapping at the top level")

    targets: dict[str, Target] = {}
    for name, values in (raw.get("targets") or {}).items():
        values = values or {}
        ids = {
            f: normalize_id(os.environ.get(f"NOTION_{str(name).upper()}_{f.upper()}") or values.get(f))
            for f in (*TARGET_FIELDS, *OPTIONAL_TARGET_FIELDS)
        }
        targets[str(name)] = Target(name=str(name), **ids)

    allowed = {
        str(kind).lower(): [str(v) for v in (values or [])]
        for kind, values in (raw.get("allowed") or {}).items()
    }

    return Settings(
        repo_root=root,
        notion_api_version=os.environ.get("NOTION_API_VERSION")
        or str(raw.get("notion_api_version") or DEFAULT_NOTION_VERSION),
        model=os.environ.get("CLAUDE_MODEL") or str(raw.get("model") or DEFAULT_MODEL),
        targets=targets,
        allowed=allowed,
        token=os.environ.get("NOTION_TOKEN") or None,
        state_path=root / os.environ.get("NOTION_SYNC_STATE", DEFAULT_STATE_PATH),
        config_path=config_path,
    )
