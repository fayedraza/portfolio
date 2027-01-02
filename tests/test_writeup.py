"""portfolio_sync.writeup_agent: Markdown parsing and idempotent page updates."""
from __future__ import annotations

import pytest

from notion_stub import block, list_response, rich
from portfolio_sync.config import Settings, Target
from portfolio_sync.writeup_agent import parse_markdown, sync_writeup
from samples import CAREER_DS, GALLERY_DS, HOME, PROJECTS, WRITEUP, make_project

TARGET = Target("staging", HOME, PROJECTS, GALLERY_DS, CAREER_DS)
KEEP_ID = "0123456789abcdef0123456789abcdef"

BODY = f"""## What is it?

It suggests
movies.

- **Fast.** Very.
- **Cheap.** Free.

| Part | Built with |
|---|---|
| Backend | Python |

<!-- notion:keep {KEEP_ID} uploaded image -->

**Code:** [github.com/u/x](https://github.com/u/x)
"""


@pytest.fixture
def settings(tmp_path):
    return Settings(
        repo_root=tmp_path, notion_api_version="2025-09-03", model="test-model",
        targets={"staging": TARGET}, allowed={}, token="secret", state_path=tmp_path / "state.json",
    )


def current_blocks() -> list[dict]:
    return [
        block("h", "heading_2", [rich("What is it?")]),
        block("img", "image", type="file", file={"url": "https://s3.example/x.png"}),
        block("p", "paragraph", [rich("It suggests movies.")]),
        block("b1", "bulleted_list_item", [rich("Fast.", bold=True), rich(" Very.")]),
        block("b2", "bulleted_list_item", [rich("Cheap.", bold=True), rich(" Free.")]),
        dict(block("t", "table", table_width=2, has_column_header=True, has_row_header=False), has_children=True),
        block("c", "paragraph", [rich("Code:", bold=True), rich(" "),
                                 rich("github.com/u/x", link="https://github.com/u/x")]),
        block("sub", "child_page", title="Details"),
    ]


def stub_page(notion_stub) -> None:
    notion_stub.on("GET", rf"blocks/{WRITEUP}/children", list_response(current_blocks()))
    notion_stub.on("GET", r"blocks/t/children", list_response([
        block("r1", "table_row", cells=[[rich("Part")], [rich("Built with")]]),
        block("r2", "table_row", cells=[[rich("Backend")], [rich("Python")]]),
    ]))


def run(settings, body, *, dry_run=False):
    return sync_writeup(settings=settings, target=TARGET, project=make_project(body=body),
                        page_id=WRITEUP, dry_run=dry_run)


def test_parse_markdown():
    desired, keep = parse_markdown(BODY)
    assert [d.kind for d in desired] == [
        "heading_2", "paragraph", "bulleted_list_item", "bulleted_list_item", "table", "paragraph",
    ]
    assert keep == {KEEP_ID}
    assert desired[1].payload["paragraph"]["rich_text"][0]["text"]["content"] == "It suggests movies."
    table = desired[4].payload["table"]
    assert table["table_width"] == 2 and len(table["children"]) == 2


def test_code_language_alias_and_unknown():
    desired, _ = parse_markdown("```py\nprint(1)\n```\n\n```klingon\nx\n```\n")
    assert [d.payload["code"]["language"] for d in desired] == ["python", "plain text"]


def test_unchanged_page_makes_no_writes(notion_stub, settings):
    stub_page(notion_stub)
    assert run(settings, BODY) is None
    assert notion_stub.writes() == []


def test_changed_paragraph_is_updated_in_place(notion_stub, settings):
    stub_page(notion_stub)
    notion_stub.on("PATCH", r"blocks/p", block("p", "paragraph"))

    summary = run(settings, BODY.replace("It suggests\nmovies.", "It suggests films."))

    (write,) = notion_stub.writes()
    assert write.path == "blocks/p"
    assert write.body["paragraph"]["rich_text"][0]["text"]["content"] == "It suggests films."
    assert summary.startswith("blocks 1 updated")


def test_new_block_appended_and_protected_blocks_stay(notion_stub, settings):
    stub_page(notion_stub)
    notion_stub.on("PATCH", rf"blocks/{WRITEUP}/children", list_response([{"id": "new"}]))

    run(settings, BODY + "\nOne more line.\n")

    (write,) = notion_stub.writes()
    assert write.body["after"] == "c"
    assert write.body["children"][0]["paragraph"]["rich_text"][0]["text"]["content"] == "One more line."
    assert notion_stub.find("DELETE", r".*") == []


def test_dry_run_writes_nothing(notion_stub, settings):
    stub_page(notion_stub)
    summary = run(settings, BODY.replace("Very.", "Very much."), dry_run=True)
    assert notion_stub.writes() == []
    assert "1 updated" in summary


def test_an_image_caption_can_contain_a_link():
    (image,), _ = parse_markdown("![Photo from [Unsplash](https://unsplash.com/p)](https://x.test/a.jpg)")
    assert image.payload["image"]["external"]["url"] == "https://x.test/a.jpg"
    plain, link = image.payload["image"]["caption"]
    assert plain["text"]["content"] == "Photo from "
    assert (link["text"]["content"], link["text"]["link"]["url"]) == ("Unsplash", "https://unsplash.com/p")


def test_inline_math_converts_to_notion_equations_without_breaking_currency():
    from portfolio_sync.richtext import inline_rich_text, signature, to_plain

    md = (
        "**Dot-product attention:** scaled dot products "
        r"($\text{softmax}({q}_{t}{K}^{\top }/\sqrt{{d}_{k}})V$) and $K$."
    )
    runs = inline_rich_text(md)
    eqs = [r["equation"]["expression"] for r in runs if r.get("type") == "equation"]
    assert eqs == [r"\text{softmax}({q}_{t}{K}^{\top }/\sqrt{{d}_{k}})V", "K"]
    assert r"\text{softmax}" in to_plain(runs)

    # Signature matches Notion's read-back shape for inline equations
    readback = [
        {**r, "annotations": {"bold": bool((r.get("annotations") or {}).get("bold"))}, "plain_text": to_plain([r])}
        for r in runs
    ]
    assert signature(runs) == signature(readback)

    # Currency ranges and prices stay literal text
    for price_text in ("$4.96 → $3.85", "costs $5-$10", "between $5 and $10", "only $50"):
        price_runs = inline_rich_text(price_text)
        assert all(r["type"] == "text" for r in price_runs)
        assert to_plain(price_runs) == price_text
