"""Turn changed files (git diff) into the entities that must be written to Notion."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from .content import (
    ABOUT_PATH,
    CAREER_PATH,
    RESEARCH_DIR,
    CareerEntry,
    Content,
    ContentError,
    Project,
    ResearchPaper,
    is_project_path,
    is_research_path,
    parse_career,
    parse_project,
    parse_research,
    subpage_project,
)
from .report import Change


@dataclass
class ChangeSet:
    full: bool = False
    about: bool = False
    projects: list[Project] = field(default_factory=list)
    removed_projects: list[Project] = field(default_factory=list)
    research: list[ResearchPaper] = field(default_factory=list)
    removed_research: list[ResearchPaper] = field(default_factory=list)
    career: list[CareerEntry] = field(default_factory=list)
    removed_career: list[CareerEntry] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def is_empty(self) -> bool:
        return not (
            self.full or self.about or self.projects or self.removed_projects
            or self.research or self.removed_research
            or self.career or self.removed_career
        )


def full_changeset(content: Content) -> ChangeSet:
    return ChangeSet(
        full=True,
        about=content.about is not None,
        projects=list(content.projects.values()),
        research=list(content.research.values()),
        career=list(content.career.values()),
    )


def diff_changeset(
    content: Content,
    diff: list[tuple[str, str]],
    read_old: Callable[[str], str | None],
) -> ChangeSet:
    cs = ChangeSet()
    by_source = {p.source: p for p in content.projects.values()}
    research_by_source = {r.source: r for r in content.research.values()}
    seen_projects: set[str] = set()
    seen_research: set[str] = set()

    for status, path in diff:
        if path == ABOUT_PATH:
            if status == "D":
                cs.notes.append(f"{path} was deleted: the about section is left as it is in Notion.")
            else:
                cs.about = content.about is not None
        elif content.about is not None and path == content.about.resume:
            cs.about = True  # same file name, new contents
        elif is_project_path(path):
            if status == "D":
                old_text = read_old(path)
                if old_text is None:
                    cs.notes.append(f"{path} was deleted but its old version could not be read; nothing archived.")
                    continue
                try:
                    old = parse_project(old_text, path)
                except ContentError as exc:
                    cs.notes.append(f"{path} was deleted; old version unreadable ({exc}); nothing archived.")
                    continue
                if old.key in content.projects:
                    cs.notes.append(f"{path} was deleted but key '{old.key}' lives on in another file; not archived.")
                    continue
                cs.removed_projects.append(old)
            else:
                project = by_source.get(path)
                if project and project.key not in seen_projects:
                    seen_projects.add(project.key)
                    cs.projects.append(project)
        elif subpage_project(path):
            project = content.projects.get(subpage_project(path))
            if status == "D":
                cs.notes.append(f"{path} was deleted: the page is left as it is in Notion.")
            elif project and project.key not in seen_projects:
                seen_projects.add(project.key)
                cs.projects.append(project)
        elif is_research_path(path):
            if status == "D":
                old_text = read_old(path)
                if old_text is None:
                    cs.notes.append(f"{path} was deleted but its old version could not be read; nothing archived.")
                    continue
                try:
                    old = parse_research(old_text, path)
                except ContentError as exc:
                    cs.notes.append(f"{path} was deleted; old version unreadable ({exc}); nothing archived.")
                    continue
                if old.key in content.research:
                    cs.notes.append(f"{path} was deleted but key '{old.key}' lives on in another file; not archived.")
                    continue
                cs.removed_research.append(old)
            else:
                paper = research_by_source.get(path)
                if paper and paper.key not in seen_research:
                    seen_research.add(paper.key)
                    cs.research.append(paper)
        elif path in (f"{RESEARCH_DIR}/.gitkeep", f"{RESEARCH_DIR}/.ingested.json"):
            continue
        elif path == CAREER_PATH:
            old_entries: dict[str, CareerEntry] = {}
            old_text = read_old(path)
            if old_text:
                try:
                    old_entries = {c.key: c for c in parse_career(old_text, path)}
                except ContentError:
                    cs.notes.append(f"Previous {path} was unreadable: every career entry is treated as changed.")
            if status == "D":
                cs.notes.append(f"{path} was deleted: every career row with a Key will be archived.")
            for key, entry in content.career.items():
                if old_entries.get(key) != entry:
                    cs.career.append(entry)
            for key, entry in old_entries.items():
                if key not in content.career:
                    cs.removed_career.append(entry)
        elif path.startswith("config/"):
            cs.notes.append(
                f"{path} changed: config changes are validated only. Run a full reconcile to push them to Notion."
            )
        elif path.startswith("content/"):
            cs.notes.append(f"{path} is not a recognised content file; ignored.")
    return cs


def offline_changes(cs: ChangeSet) -> list[Change]:
    """What a sync would touch, without reading Notion (no token available)."""
    out = []
    if cs.about:
        out.append(Change("about", "planned", ["rewrite about section"]))
    out += [Change(f"project:{p.key}", "create or update", [p.name]) for p in cs.projects]
    out += [Change(f"project:{p.key}", "archive", [p.name]) for p in cs.removed_projects]
    out += [Change(f"research:{r.key}", "create or update", [r.title]) for r in cs.research]
    out += [Change(f"research:{r.key}", "archive", [r.title]) for r in cs.removed_research]
    out += [Change(f"career:{c.key}", "create or update", [c.name]) for c in cs.career]
    out += [Change(f"career:{c.key}", "archive", [c.name]) for c in cs.removed_career]
    if cs.full:
        out.append(Change("orphans", "planned", ["archive rows whose Key is no longer in the repo"]))
    return out
