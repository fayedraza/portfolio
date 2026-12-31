"""Apply a ChangeSet to one Notion target (staging or production).

Write-up page bodies are delegated to `portfolio_sync.writeup_agent`, which exposes:

    sync_writeup(*, settings, target, project, page_id, dry_run) -> str | None

It returns a one-line summary for the report. Without it, rows, titles and
icons are still synced and the run warns that bodies were skipped.
"""
from __future__ import annotations

import importlib
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable

from .changes import ChangeSet
from .config import Settings, Target
from .content import CareerEntry, Content, Project
from .mapping import (
    GITHUB,
    KEY,
    NAME,
    ORGANIZATION,
    PERIOD,
    ROW_BODY_PREFIX,
    about_blocks,
    block_payload,
    career_plain,
    career_properties,
    emoji_icon,
    field_diff,
    page_emoji,
    page_plain,
    project_plain,
    project_properties,
    row_body_blocks,
)
from .notion_api import Notion
from .report import Report
from .richtext import mentioned_page_id, plain_rich_text, signature, to_plain

ABOUT_STOP_TYPES = {"child_database", "child_page"}
MASS_ARCHIVE_LIMIT = 3
RESUME_LABEL = "Resume"  # shown on the page instead of the file name


class SyncError(Exception):
    """A sync step cannot proceed safely."""


def load_writeup_hook() -> tuple[Callable[..., Any] | None, str | None]:
    try:
        module = importlib.import_module("portfolio_sync.writeup_agent")
    except ModuleNotFoundError as exc:
        if exc.name == "portfolio_sync.writeup_agent":
            return None, "Write-up module not installed: write-up page bodies were not synced."
        return None, f"Write-up module could not load ({exc}); write-up page bodies were not synced."
    hook = getattr(module, "sync_writeup", None)
    if hook is None:
        return None, "portfolio_sync.writeup_agent has no sync_writeup(); write-up bodies were not synced."
    return hook, None


def _norm(page_id: str) -> str:
    return page_id.replace("-", "").lower()


def _norm_url(url: str | None) -> str:
    text = (url or "").strip().lower().rstrip("/")
    text = text.replace("http://", "https://").replace("://www.", "://")
    return text[:-4] if text.endswith(".git") else text


def _same_icon(have: str | None, want: str | None) -> bool:
    return (have or "").replace("\ufe0f", "") == (want or "").replace("\ufe0f", "")


@dataclass
class RowIndex:
    by_key: dict[str, dict] = field(default_factory=dict)
    unkeyed: list[dict] = field(default_factory=list)

    def take(self, predicate: Callable[[dict], bool]) -> dict | None:
        for i, page in enumerate(self.unkeyed):
            if predicate(page_plain(page)):
                return self.unkeyed.pop(i)
        return None


class Syncer:
    def __init__(self, notion: Notion, settings: Settings, target: Target, content: Content, *,
                 dry_run: bool, writeup_hook: Callable[..., Any] | None = None,
                 allow_mass_archive: bool = False):
        self.notion = notion
        self.settings = settings
        self.target = target
        self.content = content
        self.dry_run = dry_run
        self.writeup_hook = writeup_hook
        self.allow_mass_archive = allow_mass_archive
        self.report: Report | None = None
        self._gallery: RowIndex | None = None
        self._career: RowIndex | None = None
        self._writeup_pages: dict[str, str] | None = None

    # ------------------------------------------------------------------ run
    def run(self, cs: ChangeSet, report: Report) -> None:
        self.report = report
        try:
            if not self._archive_check(cs):
                return
        except Exception as exc:
            report.errors.append(f"archive check: {type(exc).__name__}: {exc}")
            return
        if cs.about and self.content.about:
            self._guard("about", lambda: self._sync_about())
        for p in cs.projects:
            self._guard(f"project:{p.key}", lambda p=p: self._upsert_project(p))
        for p in cs.removed_projects:
            self._guard(f"project:{p.key}", lambda p=p: self._archive_project_key(p.key))
        for c in cs.career:
            self._guard(f"career:{c.key}", lambda c=c: self._upsert_career(c))
        for c in cs.removed_career:
            self._guard(f"career:{c.key}", lambda c=c: self._archive_career_key(c.key))
        if cs.full:
            self._guard("gallery", self._archive_orphan_projects)
            self._guard("career", self._archive_orphan_career)
            for name, index in (("gallery", self._gallery), ("career", self._career)):
                for page in (index.unkeyed if index else []):
                    report.warnings.append(
                        f"{name} row '{page_plain(page).get(NAME)}' ({page['id']}) has no Key and matched "
                        "nothing in the repo; left alone."
                    )

    def _archive_check(self, cs: ChangeSet) -> bool:
        """Refuse the whole run (before any write) if it would archive too much."""
        projects = {p.key for p in cs.removed_projects}
        career = {c.key for c in cs.removed_career}
        gallery_keys: set[str] = set()
        career_keys: set[str] = set()
        if projects or cs.full:
            gallery_keys = set(self._gallery_rows().by_key)
            if cs.full:
                projects |= gallery_keys - set(self.content.projects)
            projects &= gallery_keys
        if career or cs.full:
            career_keys = set(self._career_rows().by_key)
            if cs.full:
                career |= career_keys - set(self.content.career)
            career &= career_keys
        problems = []
        total = len(projects) + len(career)
        if total > MASS_ARCHIVE_LIMIT:
            problems.append(f"it would archive {total} rows (limit {MASS_ARCHIVE_LIMIT})")
        for label, doomed, keys in (("gallery", projects, gallery_keys), ("career", career, career_keys)):
            if len(keys) >= 2 and doomed == keys:
                problems.append(f"it would archive every keyed {label} row")
        if problems and not self.allow_mass_archive:
            self.report.errors.append(
                "Refusing to sync: " + "; ".join(problems) + ". Nothing was written. Check that content/ is "
                "complete; if the archive is intended, rerun with --allow-mass-archive."
            )
            return False
        if problems:
            self.report.warnings.append("Mass archive allowed by --allow-mass-archive: " + "; ".join(problems))
        return True

    def _guard(self, entity: str, fn: Callable[[], None]) -> None:
        try:
            fn()
        except Exception as exc:  # one entity failing must not stop the others
            self.report.errors.append(f"{entity}: {type(exc).__name__}: {exc}")

    # ------------------------------------------------------------ indexes
    def _load_rows(self, data_source_id: str, label: str) -> RowIndex:
        index = RowIndex()
        for page in self.notion.query_data_source(data_source_id):
            if page.get("archived") or page.get("in_trash"):
                continue
            plain = page_plain(page)
            key = (plain.get(KEY) or "").strip()
            name = (plain.get(NAME) or "").strip()
            if key:
                if key in index.by_key:
                    self.report.warnings.append(f"{label}: two rows share Key '{key}'; using the first.")
                    continue
                index.by_key[key] = page
            elif not name:
                self.report.warnings.append(f"{label}: blank row {page['id']} ignored (no Name, no Key).")
            else:
                index.unkeyed.append(page)
        return index

    def _gallery_rows(self) -> RowIndex:
        if self._gallery is None:
            self._gallery = self._load_rows(self.target.gallery_data_source, "gallery")
        return self._gallery

    def _career_rows(self) -> RowIndex:
        if self._career is None:
            self._career = self._load_rows(self.target.career_data_source, "career")
        return self._career

    def _child_pages(self) -> dict[str, str]:
        if self._writeup_pages is None:
            self._writeup_pages = {}
            for block in self.notion.children(self.target.projects_page):
                if block.get("type") == "child_page":
                    title = (block.get("child_page") or {}).get("title", "")
                    self._writeup_pages.setdefault(title.strip(), block["id"])
        return self._writeup_pages

    # --------------------------------------------------------------- about
    def _sync_about(self) -> None:
        about = self.content.about
        home = self.target.home_page
        pre: list[dict] = []
        for block in self.notion.children(home):
            if block.get("type") in ABOUT_STOP_TYPES:
                break
            pre.append(block)
        files = [b for b in pre if b.get("type") == "file"]
        pre = [b for b in pre if b.get("type") != "file"]
        desired = about_blocks(about, self.target)

        def rich_of(block: dict) -> list[dict]:
            return (block.get(block.get("type"), {}) or {}).get("rich_text", [])

        n = 0
        while n < min(len(pre), len(desired)) and pre[n].get("type") == desired[n][0]:
            n += 1
        updates = [(pre[i], desired[i]) for i in range(n) if signature(rich_of(pre[i])) != signature(desired[i][1])]
        deletes, creates = pre[n:], desired[n:]
        if creates and n == 0:
            raise SyncError(
                "no editable block before the databases to anchor the about section; "
                "add an 'About me' heading at the top of the page by hand, then rerun"
            )
        details = [
            f"{btype} {pre.index(block) + 1}: '{_short(to_plain(rich_of(block)))}' → '{_short(to_plain(rich))}'"
            for block, (btype, rich) in updates
        ]
        if deletes:
            details.append(f"remove {len(deletes)} block(s)")
        if creates:
            details.append(f"add {len(creates)} block(s)")
        upload, old_files = self._resume_plan(files)
        kept = next((b for b in files if b not in old_files), None)
        rename = kept is not None and not _has_resume_label(kept)
        if upload:
            details.append(f"{'replace' if old_files else 'add'} resume: {upload.name}")
        elif old_files:
            details.append(f"remove {len(old_files)} file(s)")
        if rename:
            details.append(f"rename resume: {_file_name(kept) or '(no name)'} → {RESUME_LABEL}")
        if not self.dry_run:
            last_id = pre[n - 1]["id"] if n else None
            for block, (btype, rich) in updates:
                self.notion.update_block(block["id"], {btype: {"rich_text": rich}})
            for block in deletes:
                self.notion.delete_block(block["id"])
            if creates:
                created = self.notion.append_children(
                    home, [block_payload(t, r) for t, r in creates], after=last_id
                )
                last_id = created[-1]["id"] if created else last_id
            if upload:  # add the new file before removing the old one
                file = {
                    "type": "file_upload",
                    "file_upload": {"id": self.notion.upload_pdf(upload)},
                    "name": RESUME_LABEL,
                }
                self.notion.append_children(
                    home, [{"object": "block", "type": "file", "file": file}], after=last_id
                )
            if rename:
                self.notion.update_block(kept["id"], {"file": {"name": RESUME_LABEL}})
            for block in old_files:
                self.notion.delete_block(block["id"])
        self.report.add("about", "update" if details else "unchanged", details)

    def _resume_plan(self, files: list[dict]) -> tuple[Path | None, list[dict]]:
        """The PDF to upload (None when Notion already has it) and the file blocks to remove."""
        resume = self.content.about.resume
        if not resume:
            return None, files
        path = self.settings.repo_root / resume
        for block in files:
            hosted = (block.get("file") or {}).get("file") or {}
            if hosted.get("url") and self.notion.download(hosted["url"]) == path.read_bytes():
                return None, [b for b in files if b is not block]
        return path, files

    # ------------------------------------------------------------ projects
    def _row_writeup(self, row_id: str) -> tuple[str | None, bool]:
        """Return (write-up page id from the row body, whether the body is exactly the standard line)."""
        blocks = self.notion.children(row_id)
        found = None
        for block in blocks:
            for run in (block.get(block.get("type"), {}) or {}).get("rich_text", []):
                found = found or mentioned_page_id(run)
        standard = (
            len(blocks) == 1
            and blocks[0].get("type") == "paragraph"
            and to_plain(blocks[0]["paragraph"].get("rich_text")).startswith(ROW_BODY_PREFIX.strip())
            and found is not None
        )
        return found, standard

    def _create_writeup(self, p: Project) -> str:
        page = self.notion.create_child_page(
            self.target.projects_page, plain_rich_text(p.writeup_title), icon=emoji_icon(p.icon)
        )
        self._child_pages()[p.writeup_title] = page["id"]
        return page["id"]

    def _sync_writeup_meta(self, p: Project, page_id: str, details: list[str]) -> None:
        page = self.notion.retrieve_page(page_id)
        title_prop = (page.get("properties") or {}).get("title") or {}
        title = to_plain(title_prop.get("title"))
        changes: dict[str, Any] = {}
        if title != p.writeup_title:
            details.append(f"write-up title: {_short(title)} → {_short(p.writeup_title)}")
            changes["properties"] = {"title": {"title": plain_rich_text(p.writeup_title)}}
        if p.icon and not _same_icon(page_emoji(page), p.icon):
            details.append(f"write-up icon: {page_emoji(page) or '(none)'} → {p.icon}")
            changes["icon"] = emoji_icon(p.icon)
        if changes and not self.dry_run:
            self.notion.update_page(page_id, **changes)

    def _sync_writeup_body(self, p: Project, page_id: str, details: list[str]) -> None:
        if not self.writeup_hook:
            return
        summary = self.writeup_hook(
            settings=self.settings, target=self.target, project=p, page_id=page_id, dry_run=self.dry_run
        )
        if summary:
            details.append(f"write-up: {summary}")
        if not p.subpages:
            return
        pages = {
            (b.get("child_page") or {}).get("title", "").strip(): b["id"]
            for b in self.notion.children(page_id) if b.get("type") == "child_page"
        }
        for sub in p.subpages:
            sub_id = pages.get(sub.title)
            if sub_id is None:
                details.append(f"new sub-page '{_short(sub.title)}'")
                if self.dry_run:
                    continue
                sub_id = self.notion.create_child_page(page_id, plain_rich_text(sub.title))["id"]
            summary = self.writeup_hook(
                settings=self.settings, target=self.target, project=replace(p, body=sub.body),
                page_id=sub_id, dry_run=self.dry_run,
            )
            if summary:
                details.append(f"sub-page '{_short(sub.title)}': {summary}")

    def _upsert_project(self, p: Project) -> None:
        entity = f"project:{p.key}"
        index = self._gallery_rows()
        row = index.by_key.get(p.key)
        matched = False
        if row is None:
            row = index.take(lambda plain: _norm_url(plain.get(GITHUB)) == _norm_url(p.github))
            matched = row is not None
        if row is None:
            writeup_id = self._child_pages().get(p.writeup_title)
            details = [f"new gallery row '{p.name}'",
                       f"write-up page '{p.writeup_title}' {'found' if writeup_id else 'will be created'}"]
            if self.dry_run:
                self.report.add(entity, "create", details)
                return
            writeup_id = writeup_id or self._create_writeup(p)
            row = self.notion.create_row(
                self.target.gallery_data_source, project_properties(p),
                icon=emoji_icon(p.icon), children=row_body_blocks(writeup_id),
            )
            index.by_key[p.key] = row
            self._sync_writeup_meta(p, writeup_id, details)
            self._sync_writeup_body(p, writeup_id, details)
            self.report.add(entity, "create", details)
            return

        details = field_diff(page_plain(row), project_plain(p))
        if matched:
            details.insert(0, "matched an existing row by GitHub URL; Key will be set")
        icon_changed = bool(p.icon) and not _same_icon(page_emoji(row), p.icon)
        if icon_changed:
            details.append(f"icon: {page_emoji(row) or '(none)'} → {p.icon}")
        props_changed = bool(details)
        writeup_id, body_ok = self._row_writeup(row["id"])
        if writeup_id is None:
            writeup_id = self._child_pages().get(p.writeup_title)
            body_ok = False
        if writeup_id is None:
            details.append("write-up page missing; will be created")
        if not body_ok:
            details.append("row body will be set to 'Full write-up: <mention>'")

        if not self.dry_run:
            if props_changed:
                self.notion.update_page(row["id"], properties=project_properties(p),
                                        icon=emoji_icon(p.icon) if icon_changed else None)
                index.by_key[p.key] = row
            writeup_id = writeup_id or self._create_writeup(p)
            if not body_ok:
                for block in self.notion.children(row["id"]):
                    self.notion.delete_block(block["id"])
                self.notion.append_children(row["id"], row_body_blocks(writeup_id))
        if writeup_id:
            self._sync_writeup_meta(p, writeup_id, details)
            self._sync_writeup_body(p, writeup_id, details)
        self.report.add(entity, "update" if details else "unchanged", details)

    def _archive_row(self, entity: str, row: dict, *, with_writeup: bool) -> None:
        details = [f"archive row '{page_plain(row).get(NAME)}'"]
        writeup_id = None
        if with_writeup:
            writeup_id, _ = self._row_writeup(row["id"])
            if writeup_id:
                details.append("archive its write-up page (and any sub-pages under it)")
        if not self.dry_run:
            self.notion.archive_page(row["id"])
            if writeup_id:
                self.notion.archive_page(writeup_id)
        self.report.add(entity, "archive", details)

    def _archive_project_key(self, key: str) -> None:
        row = self._gallery_rows().by_key.get(key)
        if row is None:
            self.report.warnings.append(f"project:{key}: removed from the repo but no row has that Key; nothing to archive.")
            return
        self._archive_row(f"project:{key}", row, with_writeup=True)
        self._gallery_rows().by_key.pop(key, None)

    def _archive_orphan_projects(self) -> None:
        index = self._gallery_rows()
        for key in [k for k in index.by_key if k not in self.content.projects]:
            self._archive_project_key(key)

    # -------------------------------------------------------------- career
    def _upsert_career(self, c: CareerEntry) -> None:
        entity = f"career:{c.key}"
        index = self._career_rows()
        row = index.by_key.get(c.key)
        matched = False
        if row is None:
            ident = (c.name.casefold(), c.organization.casefold(), c.period.casefold())
            row = index.take(lambda plain: (
                (plain.get(NAME) or "").strip().casefold(),
                (plain.get(ORGANIZATION) or "").strip().casefold(),
                (plain.get(PERIOD) or "").strip().casefold(),
            ) == ident)
            matched = row is not None
        if row is None:
            if not self.dry_run:
                index.by_key[c.key] = self.notion.create_row(self.target.career_data_source, career_properties(c))
            self.report.add(entity, "create", [f"new career row '{c.name}'"])
            return
        details = field_diff(page_plain(row), career_plain(c))
        if matched:
            details.insert(0, "matched an existing row by Name + Organization + Period; Key will be set")
        if details and not self.dry_run:
            self.notion.update_page(row["id"], properties=career_properties(c))
            index.by_key[c.key] = row
        self.report.add(entity, "update" if details else "unchanged", details)

    def _archive_career_key(self, key: str) -> None:
        row = self._career_rows().by_key.get(key)
        if row is None:
            self.report.warnings.append(f"career:{key}: removed from the repo but no row has that Key; nothing to archive.")
            return
        self._archive_row(f"career:{key}", row, with_writeup=False)
        self._career_rows().by_key.pop(key, None)

    def _archive_orphan_career(self) -> None:
        index = self._career_rows()
        for key in [k for k in index.by_key if k not in self.content.career]:
            self._archive_career_key(key)


def _file_name(block: dict) -> str:
    return (block.get("file") or {}).get("name") or ""


def _has_resume_label(block: dict) -> bool:
    # Notion may add the extension to the name it shows.
    return _file_name(block) in (RESUME_LABEL, f"{RESUME_LABEL}.pdf")


def _short(text: str, limit: int = 60) -> str:
    text = text or ""
    return text if len(text) <= limit else text[: limit - 3] + "..."
