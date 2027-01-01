"""Parse and validate content/: about.md, projects/<slug>.md, research/<slug>.md and career.yaml."""
from __future__ import annotations

import datetime as _dt
import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from urllib.parse import urlparse

import yaml

ABOUT_PATH = "content/about.md"
CAREER_PATH = "content/career.yaml"
PROJECTS_DIR = "content/projects"
RESEARCH_DIR = "content/research"
RESUME_DIR = "content/resume"
MAX_RESUME_BYTES = 5 * 1024 * 1024  # Notion's limit per file on free workspaces
LINK_TARGETS = ("projects", "research", "resume")
OPTION_KINDS = ("status", "language", "topic", "type")

ABOUT_FIELDS = frozenset({"heading", "links", "resume"})
LINK_FIELDS = frozenset({"label", "url", "notion_page", "icon"})
DATE_FIELDS = frozenset({"start", "end"})
PROJECT_FIELDS = frozenset({
    "key", "name", "icon", "summary", "status", "dates", "language", "topics",
    "github", "front_image", "manage_subpages",
})
RESEARCH_FIELDS = frozenset({
    "key", "title", "icon", "authors", "venue", "date", "summary", "url", "code", "topics",
})
CAREER_FIELDS = frozenset({
    "key", "name", "organization", "type", "period", "dates", "current", "highlights",
})

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
PARTIAL_DATE_RE = re.compile(r"^[0-9]{4}(?:-(?:0[1-9]|1[0-2]))?$")
FRONTMATTER_RE = re.compile(r"\A---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)(.*)\Z", re.S)


class ContentError(Exception):
    """A content file is malformed."""


@dataclass(frozen=True)
class Link:
    label: str
    url: str | None = None
    notion_page: str | None = None
    icon: str | None = None


@dataclass(frozen=True)
class About:
    heading: str
    paragraphs: tuple[str, ...]
    links: tuple[Link, ...]
    resume: str | None = None  # repo path of a PDF, shown as a file under the links


@dataclass(frozen=True)
class Subpage:
    """A page inside a write-up: content/projects/<key>/<name>.md."""
    title: str
    body: str
    source: str


@dataclass(frozen=True)
class Project:
    key: str
    name: str
    summary: str
    status: str
    start: str
    end: str | None
    language: str
    topics: tuple[str, ...]
    github: str
    icon: str | None
    front_image: str | None
    manage_subpages: bool
    body: str
    source: str
    subpages: tuple[Subpage, ...] = ()


@dataclass(frozen=True)
class ResearchPaper:
    key: str
    title: str
    icon: str | None
    authors: tuple[str, ...]
    venue: str | None
    date: str | None
    summary: str | None
    url: str | None
    code: str | None
    topics: tuple[str, ...]
    body: str
    source: str


@dataclass(frozen=True)
class CareerEntry:
    key: str
    name: str
    organization: str
    type: str
    period: str
    start: str
    end: str | None
    current: bool
    highlights: str


@dataclass
class Content:
    about: About | None = None
    projects: dict[str, Project] = field(default_factory=dict)
    research: dict[str, ResearchPaper] = field(default_factory=dict)
    career: dict[str, CareerEntry] = field(default_factory=dict)


def split_frontmatter(text: str, source: str) -> tuple[dict, str]:
    match = FRONTMATTER_RE.match(text.lstrip("\ufeff"))
    if not match:
        raise ContentError(f"{source}: missing YAML frontmatter between '---' lines")
    try:
        meta = yaml.safe_load(match.group(1)) or {}
    except yaml.YAMLError as exc:
        raise ContentError(f"{source}: invalid frontmatter: {exc}") from exc
    if not isinstance(meta, dict):
        raise ContentError(f"{source}: frontmatter must be a mapping")
    return meta, match.group(2)


def _check_fields(meta: dict, allowed: frozenset, where: str) -> None:
    unknown = sorted(str(k) for k in meta if k not in allowed)
    if unknown:
        raise ContentError(
            f"{where}: unknown field(s) {', '.join(repr(u) for u in unknown)} "
            f"(allowed: {', '.join(sorted(allowed))})"
        )


def _require(meta: dict, name: str, source: str) -> str:
    value = meta.get(name)
    if value is None or str(value).strip() == "":
        raise ContentError(f"{source}: '{name}' is required")
    return str(value).strip()


def _date(value, label: str, source: str) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, _dt.datetime):
        return value.date().isoformat()
    if isinstance(value, _dt.date):
        return value.isoformat()
    if isinstance(value, str):
        try:
            return _dt.date.fromisoformat(value.strip()).isoformat()
        except ValueError:
            pass
    raise ContentError(f"{source}: {label} must be a date like \"2026-09-07\", got {value!r}")


def _dates(meta: dict, source: str) -> tuple[str, str | None]:
    dates = meta.get("dates") or {}
    if not isinstance(dates, dict):
        raise ContentError(f"{source}: 'dates' must be a mapping with start and end")
    _check_fields(dates, DATE_FIELDS, f"{source}: dates")
    start = _date(dates.get("start"), "dates.start", source)
    if not start:
        raise ContentError(f"{source}: 'dates.start' is required")
    return start, _date(dates.get("end"), "dates.end", source)


def _bool(meta: dict, name: str, source: str, default: bool = False) -> bool:
    value = meta.get(name, default)
    if not isinstance(value, bool):
        raise ContentError(f"{source}: '{name}' must be true or false")
    return value


def parse_about(text: str, source: str = ABOUT_PATH) -> About:
    meta, body = split_frontmatter(text, source)
    _check_fields(meta, ABOUT_FIELDS, source)
    heading = str(meta.get("heading") or "About me").strip()
    links = []
    for i, item in enumerate(meta.get("links") or []):
        if not isinstance(item, dict) or not item.get("label"):
            raise ContentError(f"{source}: links[{i}] needs a label")
        _check_fields(item, LINK_FIELDS, f"{source}: links[{i}]")
        url, page = item.get("url"), item.get("notion_page")
        if bool(url) == bool(page):
            raise ContentError(f"{source}: links[{i}] needs exactly one of url or notion_page")
        if page and page not in LINK_TARGETS:
            raise ContentError(f"{source}: links[{i}].notion_page must be one of {', '.join(LINK_TARGETS)}")
        icon = str(item["icon"]).strip() if item.get("icon") else None
        links.append(Link(str(item["label"]), str(url) if url else None, str(page) if page else None, icon=icon))
    # A line that starts with "- " begins a bullet; it keeps that prefix. Other lines are joined.
    paragraphs = tuple(
        " ".join(line.strip() for line in part.splitlines()).strip()
        for chunk in re.split(r"\n\s*\n", body.strip())
        for part in re.split(r"\n(?=- )", chunk)
        if part.strip()
    )
    if not paragraphs:
        raise ContentError(f"{source}: the body needs at least one paragraph")
    resume = meta.get("resume")
    if resume is not None:
        resume = str(resume)
        name = resume[len(RESUME_DIR) + 1:]
        if not resume.startswith(RESUME_DIR + "/") or "/" in name or not name.lower().endswith(".pdf"):
            raise ContentError(f"{source}: resume must be a PDF directly in {RESUME_DIR}/")
    return About(heading=heading, paragraphs=paragraphs, links=tuple(links), resume=resume)


def resume_problem(root: Path, resume: str) -> str | None:
    path = root / resume
    if not path.is_file():
        return f"{ABOUT_PATH}: resume file not found: {resume}"
    if path.stat().st_size > MAX_RESUME_BYTES:
        return f"{resume}: larger than {MAX_RESUME_BYTES // (1024 * 1024)} MB"
    with path.open("rb") as handle:
        if handle.read(5) != b"%PDF-":
            return f"{resume}: not a PDF file"
    return None


def parse_project(text: str, source: str) -> Project:
    meta, body = split_frontmatter(text, source)
    _check_fields(meta, PROJECT_FIELDS, source)
    key = _require(meta, "key", source)
    if not SLUG_RE.match(key):
        raise ContentError(f"{source}: key '{key}' must be lowercase words joined by '-'")
    name = _require(meta, "name", source)
    start, end = _dates(meta, source)
    topics = meta.get("topics") or []
    if isinstance(topics, str):
        topics = [topics]
    if not isinstance(topics, list):
        raise ContentError(f"{source}: 'topics' must be a list")
    topics = [str(t).strip() for t in topics if str(t).strip()]
    if not topics:
        raise ContentError(f"{source}: 'topics' needs at least one topic")
    if len(set(topics)) != len(topics):
        raise ContentError(f"{source}: 'topics' lists the same topic twice")
    return Project(
        key=key,
        name=name,
        summary=_require(meta, "summary", source),
        status=_require(meta, "status", source),
        start=start,
        end=end,
        language=_require(meta, "language", source),
        topics=tuple(topics),
        github=_require(meta, "github", source),
        icon=str(meta["icon"]).strip() if meta.get("icon") else None,
        front_image=str(meta["front_image"]).strip() if meta.get("front_image") else None,
        manage_subpages=_bool(meta, "manage_subpages", source),
        body=body.strip("\n"),
        source=source,
    )


def parse_career(text: str, source: str = CAREER_PATH) -> list[CareerEntry]:
    try:
        data = yaml.safe_load(text) or []
    except yaml.YAMLError as exc:
        raise ContentError(f"{source}: invalid YAML: {exc}") from exc
    if isinstance(data, dict):
        data = data.get("entries") or []
    if not isinstance(data, list):
        raise ContentError(f"{source}: expected a list of entries")
    entries = []
    for i, item in enumerate(data):
        where = f"{source} entry {i + 1}"
        if not isinstance(item, dict):
            raise ContentError(f"{where}: must be a mapping")
        _check_fields(item, CAREER_FIELDS, where)
        key = _require(item, "key", where)
        if not SLUG_RE.match(key):
            raise ContentError(f"{where}: key '{key}' must be lowercase words joined by '-'")
        start, end = _dates(item, where)
        entries.append(
            CareerEntry(
                key=key,
                name=_require(item, "name", where),
                organization=str(item.get("organization") or "").strip(),
                type=_require(item, "type", where),
                period=_require(item, "period", where),
                start=start,
                end=end,
                current=_bool(item, "current", where),
                highlights=str(item.get("highlights") or "").strip(),
            )
        )
    return entries


def subpage_project(path: str) -> str | None:
    """The project key for content/projects/<key>/<name>.md, else None."""
    parts = path.split("/")
    if len(parts) == 4 and "/".join(parts[:2]) == PROJECTS_DIR and parts[3].endswith(".md"):
        return None if parts[3].startswith("_") else parts[2]
    return None


def parse_subpage(text: str, source: str) -> Subpage:
    meta, body = split_frontmatter(text, source)
    _check_fields(meta, frozenset({"title"}), source)
    if not body.strip():
        raise ContentError(f"{source}: the page has no text")
    return Subpage(title=_require(meta, "title", source), body=body.strip("\n"), source=source)


def _load_subpages(root: Path, content: Content, errors: list[str]) -> None:
    for path in sorted((root / PROJECTS_DIR).glob("*/*.md")):
        rel = path.relative_to(root).as_posix()
        key = subpage_project(rel)
        if key is None:
            continue
        project = content.projects.get(key)
        if project is None:
            errors.append(f"{rel}: there is no project '{key}'")
            continue
        if not project.manage_subpages:
            errors.append(f"{rel}: set manage_subpages: true in {project.source} to sync this page")
            continue
        try:
            page = parse_subpage(path.read_text(encoding="utf-8"), rel)
        except ContentError as exc:
            errors.append(str(exc))
            continue
        if page.title in {s.title for s in project.subpages}:
            errors.append(f"{rel}: another sub-page is also called '{page.title}'")
            continue
        content.projects[key] = replace(project, subpages=(*project.subpages, page))


def _paper_date(value, source: str) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ContentError(f"{source}: date must be YYYY, YYYY-MM or YYYY-MM-DD, got {value!r}")
    if isinstance(value, int):
        text = str(value)
    elif isinstance(value, _dt.datetime):
        return value.date().isoformat()
    elif isinstance(value, _dt.date):
        return value.isoformat()
    elif isinstance(value, str):
        text = value.strip()
    else:
        raise ContentError(f"{source}: date must be YYYY, YYYY-MM or YYYY-MM-DD, got {value!r}")
    if PARTIAL_DATE_RE.match(text):
        return text
    try:
        return _dt.date.fromisoformat(text).isoformat()
    except ValueError:
        raise ContentError(f"{source}: date must be YYYY, YYYY-MM or YYYY-MM-DD, got {value!r}") from None


def _string_list(meta: dict, name: str, source: str, *, unique: bool = False) -> tuple[str, ...]:
    raw = meta.get(name)
    if raw is None:
        return ()
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        raise ContentError(f"{source}: '{name}' must be a list")
    items = [str(v).strip() for v in raw if str(v).strip()]
    if unique and len(set(items)) != len(items):
        raise ContentError(f"{source}: '{name}' lists the same value twice")
    return tuple(items)


def parse_research(text: str, source: str) -> ResearchPaper:
    meta, body = split_frontmatter(text, source)
    _check_fields(meta, RESEARCH_FIELDS, source)
    key = _require(meta, "key", source)
    if not SLUG_RE.match(key):
        raise ContentError(f"{source}: key '{key}' must be lowercase words joined by '-'")
    title = _require(meta, "title", source)
    return ResearchPaper(
        key=key,
        title=title,
        icon=str(meta["icon"]).strip() if meta.get("icon") else None,
        authors=_string_list(meta, "authors", source),
        venue=str(meta["venue"]).strip() if meta.get("venue") else None,
        date=_paper_date(meta.get("date"), source),
        summary=str(meta["summary"]).strip() if meta.get("summary") else None,
        url=str(meta["url"]).strip() if meta.get("url") else None,
        code=str(meta["code"]).strip() if meta.get("code") else None,
        topics=_string_list(meta, "topics", source, unique=True),
        body=body.strip("\n"),
        source=source,
    )


def is_project_path(path: str) -> bool:
    if not path.startswith(PROJECTS_DIR + "/") or not path.endswith(".md"):
        return False
    name = path[len(PROJECTS_DIR) + 1:]
    return "/" not in name and not name.startswith("_")


def is_research_path(path: str) -> bool:
    if not path.startswith(RESEARCH_DIR + "/") or not path.endswith(".md"):
        return False
    name = path[len(RESEARCH_DIR) + 1:]
    return "/" not in name and not name.startswith("_")


def load_content(root: Path) -> tuple[Content, list[str]]:
    content, errors = Content(), []
    about_file = root / ABOUT_PATH
    if about_file.is_file():
        try:
            content.about = parse_about(about_file.read_text(encoding="utf-8"))
            if content.about.resume:
                problem = resume_problem(root, content.about.resume)
                if problem:
                    errors.append(problem)
            else:
                resume_dir = root / RESUME_DIR
                pdfs = sorted(p.name for p in resume_dir.glob("*.pdf")) if resume_dir.is_dir() else []
                linked_pdf = any(
                    link.label.strip().casefold() == "resume"
                    and link.url
                    and any(urlparse(link.url).path.lower().endswith("/" + pdf.lower()) for pdf in pdfs)
                    for link in content.about.links
                )
                if pdfs and not linked_pdf:
                    errors.append(
                        f"{ABOUT_PATH}: 'resume' is not set and no direct PDF link references {pdfs[0]}; "
                        f"set 'resume: {RESUME_DIR}/{pdfs[0]}' or link to its direct hosted PDF URL"
                    )
        except ContentError as exc:
            errors.append(str(exc))
    projects_dir = root / PROJECTS_DIR
    if projects_dir.is_dir():
        for path in sorted(projects_dir.glob("*.md")):
            rel = path.relative_to(root).as_posix()
            if not is_project_path(rel):
                continue
            try:
                project = parse_project(path.read_text(encoding="utf-8"), rel)
            except ContentError as exc:
                errors.append(str(exc))
                continue
            if project.key in content.projects:
                errors.append(f"{rel}: key '{project.key}' is also used by {content.projects[project.key].source}")
                continue
            content.projects[project.key] = project
            if path.stem != project.key:
                errors.append(
                    f"{rel}: key '{project.key}' must match the file name (rename the file to "
                    f"{project.key}.md, or set key: {path.stem} if this is a different project)"
                )
        _load_subpages(root, content, errors)
    research_dir = root / RESEARCH_DIR
    if research_dir.is_dir():
        titles: dict[str, str] = {}
        for path in sorted(research_dir.glob("*.md")):
            rel = path.relative_to(root).as_posix()
            if not is_research_path(rel):
                continue
            try:
                paper = parse_research(path.read_text(encoding="utf-8"), rel)
            except ContentError as exc:
                errors.append(str(exc))
                continue
            if paper.key in content.research:
                errors.append(f"{rel}: key '{paper.key}' is also used by {content.research[paper.key].source}")
                continue
            if path.stem != paper.key:
                errors.append(
                    f"{rel}: key '{paper.key}' must match the file name (rename the file to "
                    f"{paper.key}.md, or set key: {path.stem} if this is a different paper)"
                )
            if paper.title in titles:
                errors.append(f"{rel}: title '{paper.title}' is also used by {titles[paper.title]}")
                continue
            titles[paper.title] = rel
            content.research[paper.key] = paper
    career_file = root / CAREER_PATH
    if career_file.is_file():
        try:
            for entry in parse_career(career_file.read_text(encoding="utf-8")):
                if entry.key in content.career:
                    errors.append(f"{CAREER_PATH}: duplicate key '{entry.key}'")
                    continue
                content.career[entry.key] = entry
        except ContentError as exc:
            errors.append(str(exc))
    return content, errors


def validate(content: Content, allowed: dict[str, list[str]], *, check_style: bool = True) -> list[str]:
    errors: list[str] = []
    for kind in OPTION_KINDS:
        if kind not in allowed:
            errors.append(
                f"config/notion.yaml: allowed.{kind} is missing; list the {kind} options that exist in Notion"
            )

    def check(value: str, kind: str, where: str) -> None:
        options = allowed.get(kind)
        if options and value not in options:
            errors.append(
                f"{where}: '{value}' is not an allowed {kind} ({', '.join(options)}). "
                "Add the option in Notion and in config/notion.yaml first."
            )

    if content.about:
        for link in content.about.links:
            if link.label.strip().casefold() == "resume" and link.notion_page != "resume":
                parsed = urlparse(link.url or "")
                host = (parsed.hostname or "").lower()
                is_direct_pdf = (
                    parsed.scheme == "https"
                    and parsed.path.lower().endswith(".pdf")
                    and host not in ("github.com", "www.github.com", "raw.githubusercontent.com")
                )
                if not is_direct_pdf:
                    errors.append(
                        f"{ABOUT_PATH}: 'Resume' link must point to a direct hosted PDF URL "
                        f"(e.g. GitHub Pages *.github.io/.../*.pdf, not github.com) or use 'notion_page: resume'."
                    )
            if link.notion_page == "resume" and not content.about.resume:
                errors.append(
                    f"{ABOUT_PATH}: link with 'notion_page: resume' requires 'resume:' pointing to a PDF "
                    f"in {RESUME_DIR}/."
                )

    for p in content.projects.values():
        check(p.status, "status", p.source)
        check(p.language, "language", p.source)
        for topic in p.topics:
            check(topic, "topic", p.source)
        if p.end and p.end < p.start:
            errors.append(f"{p.source}: dates.end is before dates.start")
        for name, url in (("github", p.github), ("front_image", p.front_image)):
            if url and not url.startswith("https://"):
                errors.append(f"{p.source}: {name} must be an https:// URL")
    for r in content.research.values():
        for name, url in (("url", r.url), ("code", r.code)):
            if url and not url.startswith("https://"):
                errors.append(f"{r.source}: {name} must be an https:// URL")
    for c in content.career.values():
        check(c.type, "type", f"{CAREER_PATH} '{c.key}'")
        if c.end and c.end < c.start:
            errors.append(f"{CAREER_PATH} '{c.key}': dates.end is before dates.start")
    if check_style:
        from .style import validate_style

        errors.extend(validate_style(content))
    return errors
