#!/usr/bin/env python3
"""One-time, read-only export of the live Notion portfolio into content files.

Usage (from the repo root; needs NOTION_TOKEN with read access to that target):
    PYTHONPATH=sync python sync/bootstrap.py --target production
    PYTHONPATH=sync python sync/bootstrap.py --target production --out exports/content --force

It writes about.md, projects/<key>.md and career.yaml under --out (default
exports/content, gitignored). Review them, then copy them into content/,
run `portfolio-sync validate` and `portfolio-sync plan --target staging --full`.
Nothing is written to Notion.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))

from portfolio_sync.config import ConfigError, load_settings  # noqa: E402
from portfolio_sync.mapping import (  # noqa: E402
    CURRENT, DATES, FRONT_IMAGE, GITHUB, HIGHLIGHTS, KEY, LANGUAGE, NAME, ORGANIZATION,
    PERIOD, STATUS, SUMMARY, TOPIC, TYPE, page_emoji, page_plain,
)
from portfolio_sync.notion_api import Notion  # noqa: E402
from portfolio_sync.richtext import mentioned_page_id, to_plain  # noqa: E402

STOP_TYPES = {"child_database", "child_page"}
TEXT_PREFIX = {"heading_1": "# ", "heading_2": "## ", "heading_3": "### ", "paragraph": "", "quote": "> "}
LIST_PREFIX = {"bulleted_list_item": "- ", "numbered_list_item": "1. "}


def slugify(text: str | None, fallback: str = "item") -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return slug[:80].strip("-") or fallback


def unique(key: str, used: set[str]) -> str:
    candidate, n = key, 2
    while candidate in used:
        candidate = f"{key}-{n}"
        n += 1
    used.add(candidate)
    return candidate


def dump(data) -> str:
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=1000)


class Exporter:
    def __init__(self, notion: Notion, target):
        self.notion = notion
        self.target = target
        self.warnings: list[str] = []

    def warn(self, message: str) -> None:
        self.warnings.append(message)

    # ------------------------------------------------------------ rich text
    def rich_md(self, runs: list[dict] | None, where: str) -> str:
        out = []
        for run in runs or []:
            page_id = mentioned_page_id(run)
            if page_id:
                label = (run.get("plain_text") or "page").strip() or "page"
                out.append(f"[{label}](notion:{page_id})")
                continue
            if run.get("type") != "text":
                out.append(run.get("plain_text", ""))
                self.warn(f"{where}: a '{run.get('type')}' inline element was exported as plain text")
                continue
            text = (run.get("text") or {}).get("content", "").replace("\n", " ")
            link = ((run.get("text") or {}).get("link") or {}).get("url")
            bold = bool((run.get("annotations") or {}).get("bold"))
            if not text.strip():
                out.append(text)
                continue
            lead = text[: len(text) - len(text.lstrip())]
            trail = text[len(text.rstrip()):]
            core = text.strip()
            if link:
                core = f"[{core}]({link})"  # links win over bold; the sync can't express both
            elif bold:
                core = f"**{core}**"
            out.append(lead + core + trail)
        return "".join(out)

    # --------------------------------------------------------------- blocks
    def keep(self, block: dict, why: str) -> str:
        return f"<!-- notion:keep {block['id'].replace('-', '')} {why} -->"

    def table_md(self, block: dict, where: str) -> str:
        data = block.get("table") or {}
        rows = [r for r in self.notion.children(block["id"]) if r.get("type") == "table_row"]
        if not rows:
            return self.keep(block, "empty table")
        if not data.get("has_column_header"):
            self.warn(f"{where}: a table without a header row was exported with its first row as the header")
        cells = [
            [self.rich_md(c, where).replace("|", "\\|") for c in (r.get("table_row") or {}).get("cells") or []]
            for r in rows
        ]
        width = max(len(r) for r in cells)
        cells = [r + [""] * (width - len(r)) for r in cells]
        lines = ["| " + " | ".join(cells[0]) + " |", "|" + "---|" * width]
        lines += ["| " + " | ".join(r) + " |" for r in cells[1:]]
        return "\n".join(lines)

    def blocks_md(self, block_id: str, where: str) -> str:
        parts: list[tuple[str, str]] = []
        for block in self.notion.children(block_id):
            btype = block.get("type")
            data = block.get(btype) or {}
            if btype in TEXT_PREFIX or btype in LIST_PREFIX:
                if block.get("has_children"):
                    parts.append(("block", self.keep(block, f"{btype} with nested blocks")))
                    continue
                text = self.rich_md(data.get("rich_text"), where)
                if btype == "paragraph" and not text.strip():
                    continue
                if btype in LIST_PREFIX:
                    parts.append(("list", LIST_PREFIX[btype] + text))
                else:
                    parts.append(("block", TEXT_PREFIX[btype] + text))
            elif btype == "divider":
                parts.append(("block", "---"))
            elif btype == "code":
                lang = data.get("language") or "plain text"
                parts.append(("block", f"```{lang}\n{to_plain(data.get('rich_text'))}\n```"))
            elif btype == "image":
                if data.get("type") == "external":
                    caption = self.rich_md(data.get("caption"), where)
                    parts.append(("block", f"![{caption}]({data['external']['url']})"))
                else:
                    parts.append(("block", self.keep(block, "uploaded image")))
            elif btype == "table":
                parts.append(("block", self.table_md(block, where)))
            elif btype in STOP_TYPES:
                title = data.get("title", "")
                parts.append(("block", f"<!-- {btype.replace('_', ' ')} '{title}' stays in Notion (hand-edited) -->"))
            else:
                parts.append(("block", self.keep(block, btype)))
                self.warn(f"{where}: '{btype}' block kept as-is (marked notion:keep)")
        out, prev = [], None
        for kind, text in parts:
            if out:
                out.append("\n" if kind == "list" and prev == "list" else "\n\n")
            out.append(text)
            prev = kind
        return "".join(out)

    # ---------------------------------------------------------------- about
    def links_line(self, runs: list[dict]) -> list[dict] | None:
        items: list[dict] = []
        for run in runs or []:
            page_id = mentioned_page_id(run)
            if page_id:
                label = (run.get("plain_text") or "Page").strip()
                if page_id == self.target.projects_page:
                    items.append({"label": label or "Projects", "notion_page": "projects"})
                else:
                    items.append({"label": label, "url": f"https://www.notion.so/{page_id}"})
                continue
            if run.get("type") != "text":
                return None
            text = (run.get("text") or {}).get("content", "")
            link = ((run.get("text") or {}).get("link") or {}).get("url")
            if link:
                items.append({"label": text.strip(), "url": link})
            elif text.strip(" ·|\u00b7\n"):
                return None
        return items or None

    def about(self) -> str:
        heading, paragraphs, links = None, [], []
        for block in self.notion.children(self.target.home_page):
            btype = block.get("type")
            if btype in STOP_TYPES:
                break
            runs = (block.get(btype) or {}).get("rich_text") or []
            if btype.startswith("heading_") and heading is None:
                heading = to_plain(runs).strip()
                continue
            if btype == "paragraph":
                parsed = self.links_line(runs)
                if parsed is not None:
                    links = parsed
                    continue
                text = self.rich_md(runs, "about")
                if text.strip():
                    paragraphs.append(text.strip())
                continue
            if btype == "bulleted_list_item" and not block.get("has_children"):
                paragraphs.append("- " + self.rich_md(runs, "about").strip())
                continue
            self.warn(f"about: '{btype}' block above the databases was skipped; the sync would remove it")
        if any("](notion:" in p for p in paragraphs):
            self.warn("about: page mentions inside paragraphs are not supported there; edit them in about.md")
        front: dict = {"heading": heading or "About me"}
        if links:
            front["links"] = links
        return "---\n" + dump(front) + "---\n" + "\n\n".join(paragraphs) + "\n"

    # ------------------------------------------------------------- projects
    def front_image(self, row: dict, name: str) -> str | None:
        files = ((row.get("properties") or {}).get(FRONT_IMAGE) or {}).get("files") or []
        if not files:
            return None
        first = files[0]
        if first.get("type") == "external":
            return (first.get("external") or {}).get("url")
        self.warn(
            f"project '{name}': its front image is uploaded to Notion (the URL expires). front_image was "
            "left out, so the sync keeps the current image. Re-host it on GitHub to manage it from the repo."
        )
        return None

    def projects(self) -> dict[str, str]:
        out: dict[str, str] = {}
        used: set[str] = set()
        for row in self.notion.query_data_source(self.target.gallery_data_source):
            if row.get("archived") or row.get("in_trash"):
                continue
            plain = page_plain(row)
            name = (plain.get(NAME) or "").strip()
            if not name:
                self.warn(f"gallery: blank row {row['id']} skipped")
                continue
            github = plain.get(GITHUB) or ""
            base = (plain.get(KEY) or "").strip() or slugify(
                github.rstrip("/").rsplit("/", 1)[-1] if github else name
            )
            key = unique(slugify(base), used)

            # Older cards only link to a separate write-up page.
            source, blocks = row["id"], self.notion.children(row["id"])
            if len(blocks) == 1 and blocks[0].get("type") == "paragraph":
                runs = blocks[0]["paragraph"].get("rich_text") or []
                if to_plain(runs).startswith("Full write-up:"):
                    source = next((i for i in map(mentioned_page_id, runs) if i), source)
            icon, body = page_emoji(row), self.blocks_md(source, f"project {key}")
            if not body.strip():
                self.warn(f"project '{name}': its page is empty")

            start, end = plain.get(DATES) or (None, None)
            meta: dict = {"key": key, "name": name}
            if icon:
                meta["icon"] = icon
            for field_name, value in (("summary", plain.get(SUMMARY)), ("status", plain.get(STATUS))):
                if value:
                    meta[field_name] = value
            if start:
                meta["dates"] = {"start": start, **({"end": end} if end else {})}
            if plain.get(LANGUAGE):
                meta["language"] = plain.get(LANGUAGE)
            meta["topics"] = list(plain.get(TOPIC) or ())
            if github:
                meta["github"] = github
            image = self.front_image(row, name)
            if image:
                meta["front_image"] = image
            meta["manage_subpages"] = False
            out[key] = "---\n" + dump(meta) + "---\n" + body + "\n"
        return out

    # --------------------------------------------------------------- career
    def career(self) -> str:
        entries = []
        used: set[str] = set()
        for row in self.notion.query_data_source(self.target.career_data_source):
            if row.get("archived") or row.get("in_trash"):
                continue
            plain = page_plain(row)
            name = (plain.get(NAME) or "").strip()
            if not name:
                self.warn(f"career: blank row {row['id']} skipped")
                continue
            start, end = plain.get(DATES) or (None, None)
            org = (plain.get(ORGANIZATION) or "").strip()
            base = (plain.get(KEY) or "").strip() or f"{org} {name} {(start or '')[:4]}"
            entry: dict = {
                "key": unique(slugify(base), used),
                "name": name,
                "organization": org,
                "type": plain.get(TYPE),
                "period": plain.get(PERIOD) or "",
            }
            if start:
                entry["dates"] = {"start": start, **({"end": end} if end else {})}
            entry["current"] = bool(plain.get(CURRENT))
            if (plain.get(HIGHLIGHTS) or "").strip():
                entry["highlights"] = plain[HIGHLIGHTS].strip()
            entries.append(entry)
        entries.sort(key=lambda e: (e.get("dates") or {}).get("start") or "", reverse=True)
        return dump(entries)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Export the Notion portfolio into content files (read-only).")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--target", default="production")
    parser.add_argument("--out", default="exports/content")
    parser.add_argument("--force", action="store_true", help="overwrite files in --out")
    args = parser.parse_args(argv)

    root = Path(args.repo).resolve()
    try:
        settings = load_settings(root)
        target = settings.target(args.target)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if not settings.token:
        print("error: NOTION_TOKEN is not set.", file=sys.stderr)
        return 2

    out = (root / args.out).resolve()
    if out.exists() and any(out.iterdir()) and not args.force:
        print(f"error: {out} is not empty; pass --force to overwrite.", file=sys.stderr)
        return 2

    exporter = Exporter(Notion(settings.token, settings.notion_api_version), target)
    about = exporter.about()
    projects = exporter.projects()
    career = exporter.career()

    (out / "projects").mkdir(parents=True, exist_ok=True)
    (out / "about.md").write_text(about, encoding="utf-8")
    for key, text in projects.items():
        (out / "projects" / f"{key}.md").write_text(text, encoding="utf-8")
    (out / "career.yaml").write_text(career, encoding="utf-8")

    print(f"Exported about.md, {len(projects)} project(s) and career.yaml to {out}")
    for warning in exporter.warnings:
        print(f"  warning: {warning}", file=sys.stderr)
    print("Next: review, copy into content/, then `portfolio-sync validate` and "
          "`portfolio-sync plan --target staging --full`.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
