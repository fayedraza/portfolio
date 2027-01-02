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

from notion_client.errors import HTTPResponseError

from .changes import ChangeSet
from .config import Settings, Target
from .content import CareerEntry, Content, Project, ResearchPaper
from .mapping import (
    GITHUB,
    KEY,
    NAME,
    ORGANIZATION,
    PERIOD,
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
    research_markdown,
)
from .notion_api import Notion
from .report import Report
from .richtext import (
    custom_emoji_name, mentioned_page_id, page_mention, plain_rich_text, signature, text_runs, to_plain,
)

ABOUT_STOP_TYPES = {"child_database", "child_page"}
MASS_ARCHIVE_LIMIT = 3
LINKED_WRITEUP_PREFIX = "Full write-up:"
GALLERY_DATABASE_TITLE = "My Projects"
GALLERY_DATABASE_ICON = "🗂️"
RESUME_LABEL = "Resume"  # shown on the page instead of the file name
RESUME_PAGE_TITLE = "Resume"
RESUME_PAGE_ICON = "📋"
RESEARCH_PAGE_TITLE = "Paper Reviews"
RESEARCH_PAGE_LEGACY_TITLES = ("Research Papers",)
RESEARCH_PAGE_ICON = "📄"
RESEARCH_PAGE_INTRO = (
    "Notes and reviews of research papers by other authors that I've read and described in my own words."
)
_PENDING_RESEARCH_PAGE = "new-research-page"
_PENDING_RESUME_PAGE = "new-resume-page"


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
        self._project_links: dict[str, str] | None = None
        self._projects_parent: str | None = None
        self._projects_parent_loaded: bool = False
        self._research_page: str | None = None
        self._research_pages_cache: dict[str, str] | None = None
        self._resume_page: str | None = None
        self._custom_emojis: dict[str, str] | None = None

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
        for r in cs.research:
            self._guard(f"research:{r.key}", lambda r=r: self._upsert_research(r))
        for r in cs.removed_research:
            self._guard(f"research:{r.key}", lambda r=r: self._archive_research(r))
        for c in cs.career:
            self._guard(f"career:{c.key}", lambda c=c: self._upsert_career(c))
        for c in cs.removed_career:
            self._guard(f"career:{c.key}", lambda c=c: self._archive_career_key(c.key))
        if cs.full:
            self._guard("gallery", self._sync_gallery_database)
            self._guard("gallery", self._archive_orphan_projects)
            self._guard("career", self._archive_orphan_career)
            if self._research_page is not None or self.content.research:
                self._guard("research", self._warn_unmanaged_research)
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
        research = {r.title for r in cs.removed_research}
        gallery_keys: set[str] = set()
        career_keys: set[str] = set()
        research_titles: set[str] = set()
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
        if research:
            research_page_id, _ = self._resolve_research_page(create=False)
            if research_page_id:
                research_titles = set(self._research_pages(research_page_id))
            research &= research_titles
        problems = []
        total = len(projects) + len(career) + len(research)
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

    def _listed_projects(self) -> dict[str, str]:
        """Project rows linked from the Projects page, as {row id: block id}."""
        if self._project_links is None:
            self._project_links = {}
            for block in self.notion.children(self.target.projects_page):
                for run in (block.get(block.get("type")) or {}).get("rich_text") or []:
                    page_id = mentioned_page_id(run)
                    if page_id:
                        self._project_links.setdefault(_norm(page_id), block["id"])
        return self._project_links

    def _list_project(self, row_id: str, details: list[str]) -> None:
        if _norm(row_id) in self._listed_projects():
            return
        details.append("add a link on the Projects page")
        if not self.dry_run:
            link = block_payload("bulleted_list_item", [page_mention(row_id)])
            created = self.notion.append_children(self.target.projects_page, [link])
            self._project_links[_norm(row_id)] = created[0]["id"] if created else ""

    def _find_child_page(self, parent_id: str, *titles: str) -> tuple[str, str] | None:
        wants = {t.strip().casefold() for t in titles}
        for block in self.notion.children(parent_id):
            if block.get("type") == "child_page":
                raw = ((block.get("child_page") or {}).get("title") or "").strip()
                if raw.casefold() in wants:
                    return block["id"], raw
        return None

    def _projects_parent_id(self) -> str | None:
        """Current parent page ID of the Projects page, if it is a page_id."""
        if not self._projects_parent_loaded:
            proj = self.notion.retrieve_page(self.target.projects_page)
            parent = proj.get("parent") or {}
            self._projects_parent = parent.get("page_id") if parent.get("type") == "page_id" else None
            self._projects_parent_loaded = True
        return self._projects_parent

    def _remove_home_backlink(self, page_id: str, label: str, details: list[str]) -> None:
        """Remove any previously added leading '← Home' paragraph from Projects or Paper Reviews."""
        target_sig = signature(text_runs("← ") + [page_mention(self.target.home_page)])
        blocks = self.notion.children(page_id)
        if blocks and blocks[0].get("type") == "paragraph":
            first_rich = (blocks[0].get("paragraph") or {}).get("rich_text") or []
            if signature(first_rich) == target_sig:
                details.append(f"remove '← Home' link from '{label}' page")
                if not self.dry_run:
                    self.notion.delete_block(blocks[0]["id"])

    def _archive_legacy_stubs(self, blocks: list[dict], protected: set[str], details: list[str]) -> set[str]:
        """Archive 1-line 'Full write-up: <mention>' stub child pages; returns normalized archived IDs."""
        archived: set[str] = set()
        for block in blocks:
            if block.get("type") != "child_page":
                continue
            bid = _norm(block["id"])
            if bid in protected:
                continue
            if self._linked_writeup(block["id"]) is None:
                continue
            title = ((block.get("child_page") or {}).get("title") or "").strip() or block["id"]
            details.append(f"archive legacy stub '{title}'")
            archived.add(bid)
            if not self.dry_run:
                self.notion.archive_page(block["id"])
        return archived

    def _resolve_research_page(self, *, create: bool) -> tuple[str | None, bool]:
        """Find or create 'Paper Reviews', preferring configured research_page ID."""
        if self._research_page is not None:
            return self._research_page, False
        if self.target.research_page:
            self._research_page = self.target.research_page
            return self._research_page, False

        home_id = self.target.home_page
        titles = (RESEARCH_PAGE_TITLE, *RESEARCH_PAGE_LEGACY_TITLES)
        found = self._find_child_page(home_id, *titles)
        if found is None:
            legacy_parent = self._projects_parent_id()
            if legacy_parent and _norm(legacy_parent) != _norm(home_id):
                try:
                    found = self._find_child_page(legacy_parent, *titles)
                except HTTPResponseError as exc:
                    self.report.warnings.append(
                        f"research: could not inspect parent {legacy_parent} ({exc}); "
                        "set targets.<env>.research_page in config/notion.yaml."
                    )
        if found is not None:
            page_id, current_title = found
            if current_title != RESEARCH_PAGE_TITLE and not self.dry_run:
                self.notion.update_page(
                    page_id, properties={"title": {"title": plain_rich_text(RESEARCH_PAGE_TITLE)}}
                )
            self._research_page = page_id
            return page_id, False

        if not create:
            return None, False
        if self.dry_run:
            return None, True
        created = self.notion.create_child_page(
            home_id,
            plain_rich_text(RESEARCH_PAGE_TITLE),
            icon=emoji_icon(RESEARCH_PAGE_ICON),
            children=[block_payload("paragraph", plain_rich_text(RESEARCH_PAGE_INTRO))],
        )
        self._research_page = created["id"]
        self._research_pages_cache = {}
        return self._research_page, True

    def _resolve_resume_page(self, *, create: bool) -> tuple[str | None, bool]:
        """Find or create the 'Resume' child page directly under the home page."""
        if self._resume_page is not None:
            return self._resume_page, False
        found = self._find_child_page(self.target.home_page, RESUME_PAGE_TITLE)
        if found is not None:
            page_id, _ = found
            self._resume_page = page_id
            return page_id, False
        if not create:
            return None, False
        if self.dry_run:
            return None, True
        created = self.notion.create_child_page(
            self.target.home_page,
            plain_rich_text(RESUME_PAGE_TITLE),
            icon=emoji_icon(RESUME_PAGE_ICON),
        )
        self._resume_page = created["id"]
        return self._resume_page, True

    def _sync_resume_page(self, page_id: str | None, details: list[str]) -> None:
        """Keep the 'Resume' page containing the uploaded PDF as an embedded pdf block."""
        resume = self.content.about.resume
        if not resume:
            return
        path = self.settings.repo_root / resume
        if page_id is None:  # dry_run creating a brand-new Resume page
            details.append(f"add resume: {path.name}")
            return
        existing = self.notion.children(page_id)
        pdfs = [b for b in existing if b.get("type") == "pdf"]
        others = [b for b in existing if b.get("type") != "pdf"]
        kept = None
        data = path.read_bytes()
        for block in pdfs:
            hosted = (block.get("pdf") or {}).get("file") or {}
            if hosted.get("url") and self.notion.download(hosted["url"]) == data:
                kept = block
                break
        old_blocks = [b for b in pdfs if b is not kept] + others
        if kept is None:
            details.append(f"{'replace' if pdfs else 'add'} resume: {path.name}")
        elif old_blocks:
            details.append(f"remove {len(old_blocks)} extra block(s) from '{RESUME_PAGE_TITLE}' page")
        if self.dry_run:
            return
        if kept is None:
            pdf_block = {
                "object": "block",
                "type": "pdf",
                "pdf": {"type": "file_upload", "file_upload": {"id": self.notion.upload_pdf(path)}},
            }
            self.notion.append_children(page_id, [pdf_block])
        for block in old_blocks:
            self.notion.delete_block(block["id"])

    def _research_pages(self, research_page_id: str) -> dict[str, str]:
        """Child pages under 'Research Papers', as {title: page id}."""
        if self._research_pages_cache is None:
            self._research_pages_cache = {
                ((b.get("child_page") or {}).get("title") or "").strip(): b["id"]
                for b in self.notion.children(research_page_id)
                if b.get("type") == "child_page"
            }
        return self._research_pages_cache

    def _resolve_custom_emojis(self, names: list[str]) -> dict[str, str]:
        """Resolve requested workspace custom emoji names to {name_lower: id}."""
        if not names:
            return {}
        if self._custom_emojis is None:
            try:
                emojis = self.notion.list_custom_emojis()
            except Exception as exc:
                self.report.warnings.append(
                    f"about: could not list Notion custom emojis ({type(exc).__name__}: {exc}); "
                    "custom link icons skipped."
                )
                self._custom_emojis = {}
            else:
                self._custom_emojis = {
                    str(e["name"]).strip().casefold(): str(e["id"])
                    for e in emojis
                    if e.get("name") and e.get("id")
                }
        resolved: dict[str, str] = {}
        for name in dict.fromkeys(names):
            emoji_id = self._custom_emojis.get(name.casefold())
            if emoji_id:
                resolved[name.casefold()] = emoji_id
            else:
                self.report.warnings.append(
                    f"about: custom emoji ':{name}:' was not found in Notion; "
                    "upload it in Notion Settings → Emoji to show this icon."
                )
        return resolved

    # --------------------------------------------------------------- about
    def _sync_about(self) -> None:
        about = self.content.about
        home = self.target.home_page
        uses_projects = any(link.notion_page == "projects" for link in about.links)
        uses_research = any(link.notion_page == "research" for link in about.links)
        uses_resume_page = any(link.notion_page == "resume" for link in about.links)
        research_page_id: str | None = None
        research_created = False
        resume_page_id: str | None = None
        resume_created = False
        if uses_research:
            research_page_id, research_created = self._resolve_research_page(create=True)
            if research_page_id is None:
                research_page_id = _PENDING_RESEARCH_PAGE
        if uses_resume_page:
            resume_page_id, resume_created = self._resolve_resume_page(create=True)
        custom_names = [n for link in about.links if (n := custom_emoji_name(link.icon))]
        custom_emojis = self._resolve_custom_emojis(custom_names)
        home_children = self.notion.children(home)
        pre: list[dict] = []
        for block in home_children:
            if block.get("type") in ABOUT_STOP_TYPES:
                break
            pre.append(block)
        files = [b for b in pre if b.get("type") == "file"]
        pre = [b for b in pre if b.get("type") != "file"]
        desired = about_blocks(
            about,
            self.target,
            research_page=research_page_id,
            resume_page=resume_page_id or (_PENDING_RESUME_PAGE if uses_resume_page else None),
            custom_emojis=custom_emojis,
        )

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
        if resume_created:
            details.insert(0, f"create '{RESUME_PAGE_TITLE}' page")
        if research_created:
            details.insert(0, f"create '{RESEARCH_PAGE_TITLE}' page")
        if deletes:
            details.append(f"remove {len(deletes)} block(s)")
        if creates:
            details.append(f"add {len(creates)} block(s)")
        unused_resume_pages: list[str] = []
        if uses_resume_page:
            upload, old_files, rename = None, files, False
            if old_files:
                details.append(f"remove {len(old_files)} file(s)")
            self._sync_resume_page(resume_page_id, details)
        else:
            upload, old_files = self._resume_plan(files)
            kept = next((b for b in files if b not in old_files), None)
            rename = kept is not None and not _has_resume_label(kept)
            if upload:
                details.append(f"{'replace' if old_files else 'add'} resume: {upload.name}")
            elif old_files:
                details.append(f"remove {len(old_files)} file(s)")
            if rename:
                details.append(f"rename resume: {_file_name(kept) or '(no name)'} → {RESUME_LABEL}")
            for block in home_children:
                if block.get("type") == "child_page":
                    title = ((block.get("child_page") or {}).get("title") or "").strip()
                    if title.casefold() == RESUME_PAGE_TITLE.casefold():
                        unused_resume_pages.append(block["id"])
                        details.append(f"archive unused '{RESUME_PAGE_TITLE}' page")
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
            for page_id in unused_resume_pages:
                self.notion.archive_page(page_id)
        if uses_projects:
            self._remove_home_backlink(self.target.projects_page, "Projects", details)
        if uses_research and research_page_id and research_page_id != _PENDING_RESEARCH_PAGE:
            self._remove_home_backlink(research_page_id, RESEARCH_PAGE_TITLE, details)
        protected = {_norm(self.target.projects_page)}
        if research_page_id and research_page_id != _PENDING_RESEARCH_PAGE:
            protected.add(_norm(research_page_id))
        if resume_page_id:
            protected.add(_norm(resume_page_id))
        for page_id in unused_resume_pages:
            protected.add(_norm(page_id))
        self._archive_legacy_stubs(home_children, protected, details)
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
    def _linked_writeup(self, row_id: str) -> str | None:
        """The separate write-up page of a card that only says 'Full write-up: <mention>'.

        That was the layout before cards held their own write-up. Such a card keeps
        working, but the write-up is synced to the page it links to.
        """
        blocks = self.notion.children(row_id)
        if len(blocks) != 1 or blocks[0].get("type") != "paragraph":
            return None
        runs = blocks[0]["paragraph"].get("rich_text") or []
        if not to_plain(runs).startswith(LINKED_WRITEUP_PREFIX):
            return None
        return next((page_id for page_id in map(mentioned_page_id, runs) if page_id), None)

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
            details = [f"new gallery row '{p.name}'"]
            if not self.dry_run:
                row = self.notion.create_row(
                    self.target.gallery_data_source, project_properties(p), icon=emoji_icon(p.icon)
                )
                index.by_key[p.key] = row
                self._sync_writeup_body(p, row["id"], details)
                self._list_project(row["id"], details)
            self.report.add(entity, "create", details)
            return

        details = field_diff(page_plain(row), project_plain(p))
        if matched:
            details.insert(0, "matched an existing row by GitHub URL; Key will be set")
        icon_changed = bool(p.icon) and not _same_icon(page_emoji(row), p.icon)
        if icon_changed:
            details.append(f"icon: {page_emoji(row) or '(none)'} → {p.icon}")
        if details and not self.dry_run:
            self.notion.update_page(row["id"], properties=project_properties(p),
                                    icon=emoji_icon(p.icon) if icon_changed else None)
            index.by_key[p.key] = row
        linked = self._linked_writeup(row["id"])
        self._sync_writeup_body(p, linked or row["id"], details)
        if not linked:
            self._list_project(row["id"], details)
        self.report.add(entity, "update" if details else "unchanged", details)

    def _archive_row(self, entity: str, row: dict, *, project: bool) -> None:
        details = [f"archive row '{page_plain(row).get(NAME)}'"]
        linked = link_block = None
        if project:
            details[0] += " with its write-up (and any pages inside it)"
            linked = self._linked_writeup(row["id"])
            link_block = self._listed_projects().get(_norm(row["id"]))
            if link_block:
                details.append("remove its link from the Projects page")
        if not self.dry_run:
            self.notion.archive_page(row["id"])
            if linked:
                self.notion.archive_page(linked)
            if link_block:
                self.notion.delete_block(link_block)
        self.report.add(entity, "archive", details)

    def _archive_project_key(self, key: str) -> None:
        row = self._gallery_rows().by_key.get(key)
        if row is None:
            self.report.warnings.append(f"project:{key}: removed from the repo but no row has that Key; nothing to archive.")
            return
        self._archive_row(f"project:{key}", row, project=True)
        self._gallery_rows().by_key.pop(key, None)

    def _archive_orphan_projects(self) -> None:
        index = self._gallery_rows()
        for key in [k for k in index.by_key if k not in self.content.projects]:
            self._archive_project_key(key)

    def _sync_gallery_database(self) -> None:
        """Keep the Projects gallery database titled 'My Projects' with its emoji icon."""
        ds = self.notion.retrieve_data_source(self.target.gallery_data_source)
        parent = ds.get("parent") or {}
        database_id = parent.get("database_id") if parent.get("type") == "database_id" else None

        ds_title = to_plain(ds.get("title") or []).strip()
        ds_title_changed = ds_title != GALLERY_DATABASE_TITLE

        db_title_changed = False
        db_icon_changed = False
        details: list[str] = []

        if database_id:
            db = self.notion.retrieve_database(database_id)
            db_title = to_plain(db.get("title") or []).strip()
            db_icon = page_emoji(db)
            db_title_changed = db_title != GALLERY_DATABASE_TITLE
            db_icon_changed = not _same_icon(db_icon, GALLERY_DATABASE_ICON)
            if db_title_changed:
                details.append(f"title: '{db_title or '(empty)'}' → '{GALLERY_DATABASE_TITLE}'")
            if db_icon_changed:
                details.append(f"icon: {db_icon or '(none)'} → {GALLERY_DATABASE_ICON}")
        else:
            self.report.warnings.append(
                f"gallery: data source {self.target.gallery_data_source} has no parent database_id; "
                "could not check or set the database icon."
            )

        if ds_title_changed and not db_title_changed:
            details.append(f"data source title: '{ds_title or '(empty)'}' → '{GALLERY_DATABASE_TITLE}'")

        if not details:
            return
        if not self.dry_run:
            if database_id and (db_title_changed or db_icon_changed):
                self.notion.update_database(
                    database_id,
                    title_rich=plain_rich_text(GALLERY_DATABASE_TITLE) if db_title_changed else None,
                    icon=emoji_icon(GALLERY_DATABASE_ICON) if db_icon_changed else None,
                )
            if ds_title_changed:
                self.notion.update_data_source(
                    self.target.gallery_data_source,
                    title_rich=plain_rich_text(GALLERY_DATABASE_TITLE),
                )
        self.report.add("gallery", "update", details)

    # ------------------------------------------------------------ research
    def _sync_research_body(self, r: ResearchPaper, page_id: str, details: list[str]) -> None:
        if not self.writeup_hook:
            return
        rendered = research_markdown(r)
        if not rendered.strip():
            return
        summary = self.writeup_hook(
            settings=self.settings, target=self.target, project=replace(r, body=rendered),
            page_id=page_id, dry_run=self.dry_run,
        )
        if summary:
            details.append(f"notes: {summary}")

    def _upsert_research(self, r: ResearchPaper) -> None:
        entity = f"research:{r.key}"
        research_page_id, created_parent = self._resolve_research_page(create=True)
        if research_page_id is None:
            details = [f"create '{RESEARCH_PAGE_TITLE}' page", f"new paper '{r.title}'"]
            self.report.add(entity, "create", details)
            return

        pages = self._research_pages(research_page_id)
        child_id = pages.get(r.title)
        if child_id is None:
            details = [f"new paper '{r.title}'"]
            if created_parent:
                details.insert(0, f"create '{RESEARCH_PAGE_TITLE}' page")
            if not self.dry_run:
                created = self.notion.create_child_page(
                    research_page_id, plain_rich_text(r.title), icon=emoji_icon(r.icon)
                )
                child_id = created["id"]
                pages[r.title] = child_id
                self._sync_research_body(r, child_id, details)
            self.report.add(entity, "create", details)
            return

        details: list[str] = []
        if r.icon:
            existing = self.notion.retrieve_page(child_id)
            if not _same_icon(page_emoji(existing), r.icon):
                details.append(f"icon: {page_emoji(existing) or '(none)'} → {r.icon}")
                if not self.dry_run:
                    self.notion.update_page(child_id, icon=emoji_icon(r.icon))
        self._sync_research_body(r, child_id, details)
        self.report.add(entity, "update" if details else "unchanged", details)

    def _archive_research(self, r: ResearchPaper) -> None:
        entity = f"research:{r.key}"
        research_page_id, _ = self._resolve_research_page(create=False)
        if research_page_id is None:
            self.report.warnings.append(
                f"{entity}: removed from the repo but no '{RESEARCH_PAGE_TITLE}' page exists; nothing to archive."
            )
            return
        pages = self._research_pages(research_page_id)
        child_id = pages.get(r.title)
        if child_id is None:
            self.report.warnings.append(
                f"{entity}: removed from the repo but no page titled '{r.title}' was found; nothing to archive."
            )
            return
        if not self.dry_run:
            self.notion.archive_page(child_id)
        pages.pop(r.title, None)
        self.report.add(entity, "archive", [f"archive paper '{r.title}'"])

    def _warn_unmanaged_research(self) -> None:
        research_page_id, _ = self._resolve_research_page(create=False)
        if research_page_id is None:
            return
        known = {r.title for r in self.content.research.values()}
        for title, page_id in self._research_pages(research_page_id).items():
            if title not in known:
                self.report.warnings.append(
                    f"research page '{title}' ({page_id}) is not in content/research/; left alone."
                )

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
        self._archive_row(f"career:{key}", row, project=False)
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
