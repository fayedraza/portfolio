"""Thin wrappers around git for markers and change detection."""
from __future__ import annotations

import subprocess
from pathlib import Path


class GitError(Exception):
    """A git command failed."""


def tag_name(target: str) -> str:
    return f"notion/{target}"


def _git(root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    try:
        result = subprocess.run(
            ["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8"
        )
    except FileNotFoundError as exc:
        raise GitError("git is not installed or not on PATH") from exc
    if check and result.returncode != 0:
        raise GitError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result


def head(root: Path) -> str:
    return _git(root, "rev-parse", "HEAD").stdout.strip()


def resolve(root: Path, ref: str) -> str | None:
    result = _git(root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", check=False)
    return result.stdout.strip() if result.returncode == 0 else None


def is_ancestor(root: Path, ancestor: str, descendant: str) -> bool:
    """True if `ancestor` is contained in `descendant` (equal counts)."""
    return _git(root, "merge-base", "--is-ancestor", ancestor, descendant, check=False).returncode == 0


def changed_files(root: Path, since: str, until: str | None, paths: list[str]) -> list[tuple[str, str]]:
    """Changed files between two commits, or between `since` and the working tree when until is None."""
    args = ["diff", "--name-status", "--no-renames", since]
    if until:
        args.append(until)
    out = _git(root, *args, "--", *paths).stdout
    changes = []
    for line in out.splitlines():
        if not line.strip():
            continue
        status, _, path = line.partition("\t")
        changes.append((status.strip()[:1], path.strip()))
    if until is None:
        seen = {path for _, path in changes}
        untracked = _git(root, "ls-files", "--others", "--exclude-standard", "--", *paths).stdout
        for path in untracked.splitlines():
            path = path.strip()
            if path and path not in seen:
                changes.append(("A", path))
    return changes


def show_file(root: Path, ref: str, path: str) -> str | None:
    result = _git(root, "show", f"{ref}:{path}", check=False)
    return result.stdout if result.returncode == 0 else None


def dirty_paths(root: Path, paths: list[str]) -> list[str]:
    out = _git(root, "status", "--porcelain", "--", *paths).stdout
    return [line[3:] for line in out.splitlines() if line.strip()]


def move_tag(root: Path, tag: str, sha: str) -> None:
    _git(root, "tag", "-f", tag, sha)


def push_tag(root: Path, tag: str, remote: str = "origin") -> None:
    _git(root, "push", "--force", remote, f"refs/tags/{tag}")
