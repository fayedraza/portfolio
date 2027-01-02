"""Write-up page bodies: Markdown in the repo -> Notion blocks, written only where they differ.

syncer.py calls sync_writeup() for each project being synced. This step is
deterministic on purpose: the same Markdown always produces the same blocks, and
each block is compared with Notion before anything is written, so rerunning a
sync (or a full reconcile) makes no writes and never duplicates blocks.

Protected blocks are never deleted, moved or rewritten, and they stay where
they are in Notion:
  - blocks named by `<!-- notion:keep <block-id> -->` in the Markdown;
  - child pages and inline databases (for example "Results and Lessons");
  - uploaded images and files (they can't be recreated from the repo);
  - block types this converter can't produce (callouts, toggles, columns, ...);
  - headings that contain nested blocks, and list items nested more than one level.
Block IDs differ between the staging and production copies, so a keep marker
only matches one copy. That is fine: the automatic rules above protect uploaded
and unsupported blocks in both copies.

Supported Markdown: # / ## / ### headings, paragraphs (wrapped lines are joined),
- / * bullets and 1. numbered items (one nested level, indented), > quotes, --- dividers, fenced code,
pipe tables (first row is the header), ![caption](https://...) images on their
own line, **bold**, $inline math$, [label](https://...) links and [label](notion:<page-id>)
page mentions. Other HTML comments are ignored.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from .notion_api import Notion
from .richtext import inline_rich_text, page_mention, signature, text_runs

TEXT_TYPES = (
    "paragraph", "heading_1", "heading_2", "heading_3",
    "bulleted_list_item", "numbered_list_item", "quote",
)
LIST_TYPES = {"bulleted_list_item", "numbered_list_item"}
IN_PLACE_TYPES = set(TEXT_TYPES) | {"code"}
MANAGED_TYPES = set(TEXT_TYPES) | {"code", "divider", "image", "table"}
CONTAINER_TYPES = {"child_page", "child_database"}

CODE_LANGUAGES = {
    "bash", "c", "c#", "c++", "css", "diff", "docker", "go", "graphql", "html", "java",
    "javascript", "json", "kotlin", "makefile", "markdown", "mermaid", "plain text",
    "powershell", "python", "ruby", "rust", "scala", "shell", "sql", "swift",
    "typescript", "xml", "yaml",
}
CODE_ALIASES = {
    "": "plain text", "text": "plain text", "txt": "plain text", "py": "python",
    "js": "javascript", "ts": "typescript", "sh": "shell", "zsh": "shell", "yml": "yaml",
    "md": "markdown", "dockerfile": "docker", "cpp": "c++", "csharp": "c#",
}

KEEP_RE = re.compile(r"^<!--\s*notion:keep\s+([0-9a-fA-F-]{32,36})(?:\s.*?)?\s*-->$")
MENTION_RE = re.compile(r"\[([^\]]*)\]\(notion:([0-9a-fA-F-]{32,36})\)")
HEADING_RE = re.compile(r"^(#{1,3})\s+(.*)$")
BULLET_RE = re.compile(r"^[-*+]\s+(.*)$")
NUMBER_RE = re.compile(r"^\d+[.)]\s+(.*)$")
# The caption may contain links: ![Photo from [Unsplash](https://...)](https://...)
IMAGE_RE = re.compile(r"^!\[((?:[^\[\]]|\[[^\[\]]*\]\([^()\s]*\))*)\]\((https?://[^)\s]+)\)$")
DIVIDER_RE = re.compile(r"^(-{3,}|\*{3,}|_{3,})$")
TABLE_SEP_RE = re.compile(r"^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?$")
CELL_SPLIT_RE = re.compile(r"(?<!\\)\|")


def _norm_id(value: str) -> str:
    return value.replace("-", "").lower()


def rich(md: str) -> list[dict]:
    """Inline Markdown plus [label](notion:<id>) page mentions."""
    out: list[dict] = []
    pos = 0
    for match in MENTION_RE.finditer(md):
        if match.start() > pos:
            out += inline_rich_text(md[pos:match.start()])
        out.append(page_mention(_norm_id(match.group(2))))
        pos = match.end()
    if pos < len(md):
        out += inline_rich_text(md[pos:])
    return out


@dataclass
class Desired:
    kind: str
    payload: dict
    sig: tuple


def _language(lang: str) -> str:
    lang = lang.strip().lower()
    lang = CODE_ALIASES.get(lang, lang)
    return lang if lang in CODE_LANGUAGES else "plain text"


def _text_block(block_type: str, md: str) -> Desired:
    runs = rich(md)
    payload = {"object": "block", "type": block_type, block_type: {"rich_text": runs}}
    return Desired(block_type, payload, (block_type, signature(runs)))


def _list_item(block_type: str, md: str, kids: list[Desired]) -> Desired:
    item = _text_block(block_type, md)
    if kids:
        item.payload[block_type]["children"] = [k.payload for k in kids]
        item.sig = (*item.sig, tuple(k.sig for k in kids))
    return item


def _code_block(code: str, lang: str) -> Desired:
    language = _language(lang)
    runs = text_runs(code) if code else []
    payload = {"object": "block", "type": "code", "code": {"rich_text": runs, "language": language}}
    return Desired("code", payload, ("code", language, signature(runs)))


def _divider() -> Desired:
    return Desired("divider", {"object": "block", "type": "divider", "divider": {}}, ("divider",))


def _image(url: str, caption: str) -> Desired:
    cap = rich(caption) if caption else []
    payload = {
        "object": "block", "type": "image",
        "image": {"type": "external", "external": {"url": url}, "caption": cap},
    }
    return Desired("image", payload, ("image", url, signature(cap)))


def _split_row(line: str) -> list[str]:
    text = line.strip()
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|") and not text.endswith("\\|"):
        text = text[:-1]
    return [cell.strip().replace("\\|", "|") for cell in CELL_SPLIT_RE.split(text)]


def _table(rows: list[list[str]]) -> Desired:
    width = max(len(r) for r in rows)
    rich_rows = [[rich(cell) for cell in row + [""] * (width - len(row))] for row in rows]
    children = [
        {"object": "block", "type": "table_row", "table_row": {"cells": cells}} for cells in rich_rows
    ]
    payload = {
        "object": "block", "type": "table",
        "table": {"table_width": width, "has_column_header": True, "has_row_header": False,
                  "children": children},
    }
    sig = ("table", width, True, tuple(tuple(signature(c) for c in row) for row in rich_rows))
    return Desired("table", payload, sig)


def parse_markdown(md: str) -> tuple[list[Desired], set[str]]:
    """Return the desired blocks and the block IDs named by notion:keep markers."""
    blocks: list[Desired] = []
    keep: set[str] = set()
    lines = md.splitlines()
    para: list[str] = []
    i = 0

    def flush() -> None:
        if para:
            blocks.append(_text_block("paragraph", " ".join(para)))
            para.clear()

    def continuation(start: int) -> tuple[list[str], int]:
        extra, j = [], start
        while j < len(lines):
            raw = lines[j]
            if not raw.strip() or raw[:1] not in (" ", "\t"):
                break
            stripped = raw.strip()
            if BULLET_RE.match(stripped) or NUMBER_RE.match(stripped):
                break
            extra.append(stripped)
            j += 1
        return extra, j

    while i < len(lines):
        s = lines[i].strip()
        if not s:
            flush()
            i += 1
            continue
        keep_match = KEEP_RE.match(s)
        if keep_match:
            flush()
            keep.add(_norm_id(keep_match.group(1)))
            i += 1
            continue
        if s.startswith("<!--"):
            flush()
            while i < len(lines) and "-->" not in lines[i]:
                i += 1
            i += 1
            continue
        if s.startswith("```"):
            flush()
            lang = s[3:].strip()
            body: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                body.append(lines[i])
                i += 1
            i += 1
            blocks.append(_code_block("\n".join(body), lang))
            continue
        heading = HEADING_RE.match(s)
        if heading:
            flush()
            blocks.append(_text_block(f"heading_{len(heading.group(1))}", heading.group(2).strip()))
            i += 1
            continue
        if DIVIDER_RE.match(s):
            flush()
            blocks.append(_divider())
            i += 1
            continue
        image = IMAGE_RE.match(s)
        if image:
            flush()
            blocks.append(_image(image.group(2), image.group(1)))
            i += 1
            continue
        if s.startswith("|") and i + 1 < len(lines) and TABLE_SEP_RE.match(lines[i + 1].strip()):
            flush()
            rows = [_split_row(s)]
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(_split_row(lines[i]))
                i += 1
            blocks.append(_table(rows))
            continue
        for regex, block_type in ((BULLET_RE, "bulleted_list_item"), (NUMBER_RE, "numbered_list_item")):
            item = regex.match(s)
            if item:
                flush()
                extra, i = continuation(i + 1)
                kids: list[Desired] = []
                while i < len(lines) and lines[i][:1] in (" ", "\t"):
                    nested = lines[i].strip()
                    bullet, number = BULLET_RE.match(nested), NUMBER_RE.match(nested)
                    if not (bullet or number):
                        break
                    more, i = continuation(i + 1)
                    kids.append(_text_block(
                        "bulleted_list_item" if bullet else "numbered_list_item",
                        " ".join([(bullet or number).group(1).strip(), *more]),
                    ))
                blocks.append(_list_item(block_type, " ".join([item.group(1).strip(), *extra]), kids))
                break
        else:
            if s.startswith(">"):
                flush()
                blocks.append(_text_block("quote", s.lstrip(">").strip()))
                i += 1
            else:
                para.append(s)
                i += 1
    flush()
    return blocks, keep


# ------------------------------------------------------------------ comparing
def _nested_items(notion: Notion, block: dict) -> list[dict] | None:
    """The items nested in a list item, or None if it holds anything this converter can't rebuild."""
    if "_nested" not in block:
        kids = notion.children(block["id"])
        simple = all(k.get("type") in LIST_TYPES and not k.get("has_children") for k in kids)
        block["_nested"] = kids if simple else None
    return block["_nested"]


def is_protected(notion: Notion, block: dict, keep: set[str]) -> bool:
    block_type = block.get("type")
    if _norm_id(block.get("id", "")) in keep:
        return True
    if block_type in CONTAINER_TYPES or block_type not in MANAGED_TYPES:
        return True
    if block_type == "image" and (block.get("image") or {}).get("type") != "external":
        return True
    if block.get("has_children") and block_type in LIST_TYPES:
        return _nested_items(notion, block) is None
    if block.get("has_children") and block_type != "table":
        return True
    return False


def current_signature(notion: Notion, block: dict) -> tuple:
    block_type = block.get("type")
    data = block.get(block_type) or {}
    if block_type in TEXT_TYPES:
        sig = (block_type, signature(data.get("rich_text")))
        if block_type in LIST_TYPES and block.get("has_children"):
            return (*sig, tuple(current_signature(notion, k) for k in _nested_items(notion, block) or []))
        return sig
    if block_type == "code":
        return ("code", data.get("language"), signature(data.get("rich_text")))
    if block_type == "divider":
        return ("divider",)
    if block_type == "image":
        return ("image", (data.get("external") or {}).get("url"), signature(data.get("caption")))
    if block_type == "table":
        rows = [r for r in notion.children(block["id"]) if r.get("type") == "table_row"]
        cells = tuple(
            tuple(signature(c) for c in ((r.get("table_row") or {}).get("cells") or [])) for r in rows
        )
        return ("table", data.get("table_width"), bool(data.get("has_column_header")), cells)
    return ("other", block_type, block.get("id"))


@dataclass
class Plan:
    updates: list[tuple[dict, Desired]] = field(default_factory=list)
    deletes: list[dict] = field(default_factory=list)
    inserts: list[tuple[str | None, list[Desired]]] = field(default_factory=list)  # (after block, blocks)
    protected: int = 0

    def is_empty(self) -> bool:
        return not (self.updates or self.deletes or self.inserts)


def make_plan(notion: Notion, current: list[dict], desired: list[Desired], keep: set[str]) -> Plan:
    """The smallest set of edits, each made where it belongs, so protected blocks keep their place."""
    managed = [b for b in current if not is_protected(notion, b, keep)]
    plan = Plan(protected=len(current) - len(managed))
    have = [current_signature(notion, b) for b in managed]
    matcher = SequenceMatcher(None, have, [d.sig for d in desired], autojunk=False)
    for tag, i, i_end, j, j_end in matcher.get_opcodes():
        if tag == "equal":
            continue
        # Rewrite in place for as long as the kinds line up. Nested items are replaced instead.
        while (
            i < i_end and j < j_end and managed[i].get("type") == desired[j].kind
            and desired[j].kind in IN_PLACE_TYPES and "_nested" not in managed[i]
            and "children" not in desired[j].payload[desired[j].kind]
        ):
            plan.updates.append((managed[i], desired[j]))
            i, j = i + 1, j + 1
        deletes, creates = managed[i:i_end], desired[j:j_end]
        if creates and i == 0 and managed:
            # Notion can only insert after a block. To go first, take the place of the
            # first managed block, adding it back below if it was meant to stay.
            if not deletes:
                creates = creates + [desired[j_end]]
                deletes = managed[:1]
            plan.inserts.append((managed[0]["id"], creates))
        elif creates:
            plan.inserts.append((managed[i - 1]["id"] if i else None, creates))
        plan.deletes += deletes
    return plan


def apply_plan(notion: Notion, page_id: str, plan: Plan) -> None:
    for block, want in plan.updates:
        notion.update_block(block["id"], {want.kind: want.payload[want.kind]})
    # Last first, so two groups that follow the same block end up in page order.
    for after, blocks in reversed(plan.inserts):
        notion.append_children(page_id, [d.payload for d in blocks], after=after)
    for block in plan.deletes:
        notion.delete_block(block["id"])


def describe(plan: Plan) -> str | None:
    if plan.is_empty():
        return None
    parts = []
    if plan.updates:
        parts.append(f"{len(plan.updates)} updated")
    if plan.deletes:
        parts.append(f"{len(plan.deletes)} removed")
    if plan.inserts:
        parts.append(f"{sum(len(blocks) for _, blocks in plan.inserts)} added")
    text = "blocks " + ", ".join(parts)
    if plan.protected:
        text += f" ({plan.protected} protected block(s) left in place)"
    return text


def sync_writeup(*, settings, target, project, page_id: str, dry_run: bool) -> str | None:
    """Bring the write-up page body in line with project.body. Returns a one-line summary or None."""
    if not project.body.strip():
        # An empty body in the repo never wipes the page.
        return None
    desired, keep = parse_markdown(project.body)
    notion = Notion(settings.token, settings.notion_api_version)
    plan = make_plan(notion, notion.children(page_id), desired, keep)
    if not dry_run and not plan.is_empty():
        apply_plan(notion, page_id, plan)
    return describe(plan)
