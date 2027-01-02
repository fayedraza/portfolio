"""Helpers for Notion rich text: plain text, light inline Markdown, page mentions."""
from __future__ import annotations

import re

MAX_TEXT = 2000
_INLINE = re.compile(
    r"\*\*(.+?)\*\*"
    r"|\[([^\]]+)\]\((https?://[^)\s]+)\)"
    r"|(?<!\\)(?<!\$)\$(?!\$)([^\s$](?:[^$\n]*?[^\s$\\])?)\$(?!\$)(?!\d)"
)
_CUSTOM_EMOJI = re.compile(r"^:([A-Za-z0-9_-]+):$")


def equation_run(expression: str) -> dict:
    return {"type": "equation", "equation": {"expression": expression}}


def text_runs(content: str, *, bold: bool = False, link: str | None = None) -> list[dict]:
    runs = []
    for i in range(0, len(content), MAX_TEXT):
        run: dict = {
            "type": "text",
            "text": {"content": content[i:i + MAX_TEXT], "link": {"url": link} if link else None},
        }
        if bold:
            run["annotations"] = {"bold": True}
        runs.append(run)
    return runs


def plain_rich_text(content: str | None) -> list[dict]:
    return text_runs(content) if content else []


def inline_rich_text(md: str) -> list[dict]:
    """Supports **bold**, [label](https://url), and $inline math$; everything else is literal text."""
    out: list[dict] = []
    pos = 0
    for match in _INLINE.finditer(md):
        if match.start() > pos:
            out += text_runs(md[pos:match.start()])
        if match.group(1) is not None:
            out += text_runs(match.group(1), bold=True)
        elif match.group(2) is not None:
            out += text_runs(match.group(2), link=match.group(3))
        else:
            out.append(equation_run(match.group(4)))
        pos = match.end()
    if pos < len(md):
        out += text_runs(md[pos:])
    return out


def page_mention(page_id: str, *, color: str | None = None) -> dict:
    run: dict = {"type": "mention", "mention": {"type": "page", "page": {"id": page_id}}}
    if color:
        run["annotations"] = {"color": color}
    return run


def custom_emoji_name(icon: str | None) -> str | None:
    """Return the workspace custom emoji name for ':name:', else None."""
    if not icon:
        return None
    match = _CUSTOM_EMOJI.match(icon.strip())
    return match.group(1) if match else None


def custom_emoji_mention(emoji_id: str) -> dict:
    return {"type": "mention", "mention": {"type": "custom_emoji", "custom_emoji": {"id": emoji_id}}}


def mentioned_page_id(run: dict) -> str | None:
    if run.get("type") != "mention":
        return None
    mention = run.get("mention") or {}
    if mention.get("type") != "page":
        return None
    return (mention.get("page") or {}).get("id", "").replace("-", "").lower() or None


def mentioned_custom_emoji_id(run: dict) -> str | None:
    if run.get("type") != "mention":
        return None
    mention = run.get("mention") or {}
    if mention.get("type") != "custom_emoji":
        return None
    return (mention.get("custom_emoji") or {}).get("id", "").replace("-", "").lower() or None


def to_plain(rich: list[dict] | None) -> str:
    parts = []
    for run in rich or []:
        if "plain_text" in run:
            parts.append(run["plain_text"])
        elif run.get("type") == "equation":
            parts.append((run.get("equation") or {}).get("expression", ""))
        else:
            parts.append((run.get("text") or {}).get("content", ""))
    return "".join(parts)


def signature(rich: list[dict] | None) -> tuple:
    """Comparable form of rich text: text runs (merged), equations, links, bold, page and custom emoji mentions."""
    sig: list[tuple] = []
    for run in rich or []:
        if run.get("type") == "equation":
            expr = (run.get("equation") or {}).get("expression", run.get("plain_text", ""))
            sig.append(("eq", expr))
            continue
        page_id = mentioned_page_id(run)
        if page_id:
            color = (run.get("annotations") or {}).get("color") or "default"
            sig.append(("m", page_id) if color == "default" else ("m", page_id, color))
            continue
        emoji_id = mentioned_custom_emoji_id(run)
        if emoji_id:
            sig.append(("ce", emoji_id))
            continue
        if run.get("type") == "mention":
            sig.append(("m?", run.get("plain_text", "")))
            continue
        text = run.get("text") or {}
        content = text.get("content", run.get("plain_text", ""))
        link = (text.get("link") or {}).get("url")
        bold = bool((run.get("annotations") or {}).get("bold"))
        if sig and sig[-1][0] == "t" and sig[-1][2] == link and sig[-1][3] == bold:
            sig[-1] = ("t", sig[-1][1] + content, link, bold)
        else:
            sig.append(("t", content, link, bold))
    return tuple(sig)
