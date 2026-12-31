"""Collects what a run did and renders it as Markdown (stdout and job summary)."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Change:
    entity: str
    action: str
    details: list[str] = field(default_factory=list)


@dataclass
class Report:
    target_name: str
    page_url: str
    commit: str
    since: str | None
    since_source: str | None
    full: bool
    dry_run: bool
    changes: list[Change] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def add(self, entity: str, action: str, details: list[str] | None = None) -> None:
        self.changes.append(Change(entity, action, list(details or [])))

    def to_markdown(self) -> str:
        mode = "full reconcile" if self.full else f"changes since `{(self.since or '')[:7]}` ({self.since_source})"
        lines = [
            f"## Notion sync: {self.target_name}{' (dry run)' if self.dry_run else ''}",
            "",
            f"Commit `{self.commit[:7]}`, {mode}. Page: {self.page_url}",
            "",
        ]
        if self.changes:
            lines += ["| Entity | Action | Details |", "|---|---|---|"]
            for c in self.changes:
                details = "<br>".join(_cell(d) for d in c.details) or "–"
                lines.append(f"| `{c.entity}` | {c.action} | {details} |")
            lines.append("")
        for title, items in (("Warnings", self.warnings), ("Errors", self.errors)):
            if items:
                lines += [f"### {title}", ""] + [f"- {_cell(i)}" for i in items] + [""]
        return "\n".join(lines)


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")
