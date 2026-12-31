"""Local sync-state file: last synced commit per target (gitignored).

In CI the git tags notion/<target> are the markers; this file lets local runs
remember where they left off without pushing tags.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
from pathlib import Path


def load_state(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {"targets": {}}
    if not isinstance(data, dict) or not isinstance(data.get("targets"), dict):
        return {"targets": {}}
    return data


def get_commit(path: Path, target: str) -> str | None:
    entry = load_state(path)["targets"].get(target) or {}
    return entry.get("commit")


def record_sync(path: Path, target: str, commit: str, *, full: bool) -> None:
    data = load_state(path)
    data["targets"][target] = {
        "commit": commit,
        "mode": "full" if full else "incremental",
        "synced_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
