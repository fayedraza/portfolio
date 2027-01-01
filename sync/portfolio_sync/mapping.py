"""Map repo entities to Notion properties and blocks, and Notion pages back to plain values."""
from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

from .config import Target
from .content import About, CareerEntry, Project, ResearchPaper
from .richtext import (
    custom_emoji_mention, custom_emoji_name, inline_rich_text, page_mention, plain_rich_text, text_runs,
)

# Property names as they exist in Notion today (see the researcher's map).
NAME, SUMMARY, STATUS, DATES = "Name", "Summary", "Status", "Dates"
LANGUAGE, TOPIC, GITHUB, FRONT_IMAGE, KEY = "Language", "Topic", "GitHub", "Front image", "Key"
ORGANIZATION, TYPE, PERIOD, CURRENT, HIGHLIGHTS = "Organization", "Type", "Period", "Current", "Highlights"


def emoji_icon(icon: str | None) -> dict | None:
    return {"type": "emoji", "emoji": icon} if icon else None


def page_emoji(page: dict) -> str | None:
    icon = page.get("icon") or {}
    return icon.get("emoji") if icon.get("type") == "emoji" else None


def _file_name(url: str) -> str:
    name = urlparse(url).path.rsplit("/", 1)[-1] or "image"
    return name[:100]


def _date(start: str | None, end: str | None) -> dict:
    return {"date": {"start": start, "end": end} if start else None}


def project_properties(p: Project) -> dict:
    props = {
        NAME: {"title": plain_rich_text(p.name)},
        SUMMARY: {"rich_text": plain_rich_text(p.summary)},
        STATUS: {"select": {"name": p.status}},
        DATES: _date(p.start, p.end),
        LANGUAGE: {"select": {"name": p.language}},
        TOPIC: {"multi_select": [{"name": t} for t in p.topics]},
        GITHUB: {"url": p.github},
        KEY: {"rich_text": plain_rich_text(p.key)},
    }
    # No front_image in the repo means "leave Notion's image alone" (it may be an upload).
    if p.front_image:
        props[FRONT_IMAGE] = {"files": [
            {"type": "external", "name": _file_name(p.front_image), "external": {"url": p.front_image}}
        ]}
    return props


def project_plain(p: Project) -> dict[str, Any]:
    plain: dict[str, Any] = {
        NAME: p.name,
        SUMMARY: p.summary,
        STATUS: p.status,
        DATES: (p.start, p.end),
        LANGUAGE: p.language,
        TOPIC: tuple(sorted(p.topics)),
        GITHUB: p.github,
        KEY: p.key,
    }
    if p.front_image:
        plain[FRONT_IMAGE] = (p.front_image,)
    return plain


def career_properties(c: CareerEntry) -> dict:
    # "Bar start" / "Bar end" are formulas and are never written.
    return {
        NAME: {"title": plain_rich_text(c.name)},
        ORGANIZATION: {"rich_text": plain_rich_text(c.organization)},
        TYPE: {"select": {"name": c.type}},
        PERIOD: {"rich_text": plain_rich_text(c.period)},
        DATES: _date(c.start, c.end),
        CURRENT: {"checkbox": c.current},
        HIGHLIGHTS: {"rich_text": plain_rich_text(c.highlights)},
        KEY: {"rich_text": plain_rich_text(c.key)},
    }


def career_plain(c: CareerEntry) -> dict[str, Any]:
    return {
        NAME: c.name,
        ORGANIZATION: c.organization,
        TYPE: c.type,
        PERIOD: c.period,
        DATES: (c.start, c.end),
        CURRENT: c.current,
        HIGHLIGHTS: c.highlights,
        KEY: c.key,
    }


def page_plain(page: dict) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, prop in (page.get("properties") or {}).items():
        kind = prop.get("type")
        if kind in ("title", "rich_text"):
            out[name] = "".join(r.get("plain_text", "") for r in prop.get(kind) or [])
        elif kind == "select":
            sel = prop.get("select")
            out[name] = sel.get("name") if sel else None
        elif kind == "multi_select":
            out[name] = tuple(sorted(o.get("name", "") for o in prop.get("multi_select") or []))
        elif kind == "date":
            d = prop.get("date")
            out[name] = (d["start"][:10], (d.get("end") or "")[:10] or None) if d else None
        elif kind == "url":
            out[name] = prop.get("url")
        elif kind == "checkbox":
            out[name] = bool(prop.get("checkbox"))
        elif kind == "files":
            urls = []
            for f in prop.get("files") or []:
                ref = f.get("external") or f.get("file") or {}
                urls.append(ref.get("url"))
            out[name] = tuple(urls)
    return out


def _fmt(value: Any) -> str:
    if value is None or value == "" or value == ():
        return "(empty)"
    if isinstance(value, tuple):
        value = " → ".join(str(v) for v in value if v) if len(value) == 2 and all(
            isinstance(v, (str, type(None))) and (v is None or v[:4].isdigit()) for v in value
        ) else ", ".join(str(v) for v in value)
    text = str(value)
    return text if len(text) <= 80 else text[:77] + "..."


def field_diff(current: dict[str, Any], desired: dict[str, Any]) -> list[str]:
    details = []
    for name, want in desired.items():
        if name not in current:
            details.append(f"property '{name}' is missing in Notion; add it to the database")
            continue
        have = current[name]
        if (have or None) != (want or None):
            details.append(f"{name}: {_fmt(have)} → {_fmt(want)}")
    return details


def block_payload(block_type: str, rich: list[dict]) -> dict:
    return {"object": "block", "type": block_type, block_type: {"rich_text": rich}}


def about_blocks(
    about: About,
    target: Target,
    *,
    research_page: str | None = None,
    resume_page: str | None = None,
    custom_emojis: dict[str, str] | None = None,
) -> list[tuple[str, list[dict]]]:
    blocks: list[tuple[str, list[dict]]] = [("heading_2", inline_rich_text(about.heading))]
    for p in about.paragraphs:
        is_bullet = p.startswith("- ")
        blocks.append((
            "bulleted_list_item" if is_bullet else "paragraph",
            inline_rich_text(p[2:].strip() if is_bullet else p),
        ))
    if about.links:
        rich: list[dict] = []
        emojis = {k.casefold(): v for k, v in (custom_emojis or {}).items()}
        for i, link in enumerate(about.links):
            if i:
                rich += text_runs(" · ")
            if link.icon:
                name = custom_emoji_name(link.icon)
                if name:
                    emoji_id = emojis.get(name.casefold())
                    if emoji_id:
                        rich.append(custom_emoji_mention(emoji_id))
                        rich += text_runs(" ")
                else:
                    rich += text_runs(f"{link.icon} ")
            if link.url:
                rich += text_runs(link.label, bold=True, link=link.url)
            else:
                if link.notion_page == "projects":
                    page = target.projects_page
                elif link.notion_page == "research":
                    page = research_page or target.research_page
                elif link.notion_page == "resume":
                    page = resume_page or target.home_page
                else:
                    page = target.home_page
                rich.append(page_mention(page, color="gray"))
        blocks.append(("paragraph", rich))
    return blocks


RESEARCH_REVIEW_NOTE = (
    "**Paper Review** — my personal notes and summary of a research paper by the authors below."
)


def research_markdown(paper: ResearchPaper) -> str:
    """Render a research paper's frontmatter metadata and body into deterministic Markdown."""
    header: list[str] = [RESEARCH_REVIEW_NOTE]
    if paper.authors:
        header.append(f"**Authors:** {', '.join(paper.authors)}")
    meta_parts: list[str] = []
    if paper.venue:
        meta_parts.append(f"**Venue:** {paper.venue}")
    if paper.date:
        meta_parts.append(f"**Date:** {paper.date}")
    if meta_parts:
        header.append(" · ".join(meta_parts))
    if paper.topics:
        header.append(f"**Topics:** {', '.join(paper.topics)}")
    links: list[str] = []
    if paper.url:
        links.append(f"[Paper]({paper.url})")
    if paper.code:
        links.append(f"[Code]({paper.code})")
    if links:
        header.append(f"**Links:** {' · '.join(links)}")

    sections: list[str] = []
    if header:
        sections.append("\n\n".join(header))
    if paper.summary:
        sections.append(f"> {paper.summary}")
    body = paper.body.strip()
    if sections and body:
        return "\n\n".join(sections) + "\n\n---\n\n" + body
    if sections:
        return "\n\n".join(sections)
    return body
