"""Pages inside a write-up, and edits in the middle of a page."""
from __future__ import annotations

import random

import pytest

from notion_stub import block, list_response
from portfolio_sync import writeup_agent as w
from portfolio_sync.changes import ChangeSet, diff_changeset
from portfolio_sync.content import Content, load_content, subpage_project
from portfolio_sync.syncer import Syncer
from samples import WRITEUP, make_project

PAGE = "content/projects/movie-idea-generator/details.md"


class FakePage:
    """Holds a page's blocks and applies edits the way Notion does."""

    def __init__(self, md: str) -> None:
        self.count, self.nested, self.blocks = 0, {}, []
        self.append_children("page", [d.payload for d in w.parse_markdown(md)[0]])

    def _make(self, payload: dict) -> dict:
        self.count += 1
        kind = payload["type"]
        made = {"id": f"b{self.count}", "type": kind,
                kind: {k: v for k, v in payload[kind].items() if k != "children"}}
        if payload[kind].get("children"):
            made["has_children"] = True
            self.nested[made["id"]] = [self._make(c) for c in payload[kind]["children"]]
        return made

    def children(self, block_id):
        return self.nested.get(block_id, [])

    def append_children(self, page_id, children, *, after=None):
        at = [b["id"] for b in self.blocks].index(after) + 1 if after else len(self.blocks)
        self.blocks[at:at] = [self._make(c) for c in children]

    def update_block(self, block_id, payload):
        next(b for b in self.blocks if b["id"] == block_id).update(payload)

    def delete_block(self, block_id):
        self.blocks = [b for b in self.blocks if b["id"] != block_id]

    def protect(self, at: int) -> None:
        self.blocks.insert(at, {"id": "IMG", "type": "image", "image": {"type": "file"}})

    def edit(self, md: str) -> str | None:
        desired, keep = w.parse_markdown(md)
        plan = w.make_plan(self, list(self.blocks), desired, keep)
        w.apply_plan(self, "page", plan)
        managed = [b for b in self.blocks if b["id"] != "IMG"]
        assert [w.current_signature(self, b) for b in managed] == [d.sig for d in desired]
        assert w.make_plan(self, list(self.blocks), desired, keep).is_empty()
        return w.describe(plan)


def test_a_section_added_mid_page_leaves_the_rest_alone():
    page = FakePage("## A\n\none\n\n## B\n\ntwo\n\n## C\n\nthree")
    page.protect(4)  # an uploaded diagram between "two" and "C"
    summary = page.edit("## A\n\none\n\n### New\n\n| x | y |\n|---|---|\n| 1 | 2 |\n\n## B\n\ntwo\n\n## C\n\nthree")
    assert summary.startswith("blocks 2 added")
    ids = [b["id"] for b in page.blocks]
    assert ids[-4:] == ["b4", "IMG", "b5", "b6"]


def test_text_can_be_added_at_the_very_top():
    page = FakePage("one\n\ntwo")
    page.edit("## Title\n\none\n\nbetween\n\ntwo")


def test_nested_bullets_are_kept_and_edited():
    md = "- top:\n  - a\n  - b\n- last"
    page = FakePage(md)
    assert page.edit(md) is None
    page.edit(md.replace("  - b", "  - b\n  - c"))


def test_random_edits_always_end_up_matching():
    rng = random.Random(7)
    parts = ["## H1", "## H2", "one", "two", "three", "- a", "- b\n  - n", "---", "| x |\n|---|\n| 1 |", "> q"]
    for _ in range(400):
        page = FakePage("\n\n".join(rng.choices(parts, k=rng.randint(1, 8))))
        page.protect(rng.randint(0, len(page.blocks)))
        page.edit("\n\n".join(rng.choices(parts, k=rng.randint(1, 8))))


# ------------------------------------------------------------------ files
def _write(root, manage: bool, text="---\ntitle: Details\n---\nHello.\n"):
    from samples import project_md
    main = root / "content/projects/movie-idea-generator.md"
    main.parent.mkdir(parents=True)
    main.write_text(project_md(manage_subpages=manage), encoding="utf-8")
    (root / PAGE).parent.mkdir()
    (root / PAGE).write_text(text, encoding="utf-8")


def test_subpages_load_with_their_project(tmp_path):
    _write(tmp_path, True)
    content, errors = load_content(tmp_path)
    assert errors == []
    (sub,) = content.projects["movie-idea-generator"].subpages
    assert (sub.title, sub.body) == ("Details", "Hello.")


def test_subpages_need_the_setting(tmp_path):
    _write(tmp_path, False)
    assert "manage_subpages: true" in load_content(tmp_path)[1][0]


def test_an_empty_subpage_is_an_error(tmp_path):
    _write(tmp_path, True, "---\ntitle: Details\n---\n\n")
    assert "no text" in load_content(tmp_path)[1][0]


def test_changing_only_a_subpage_syncs_its_project():
    project = make_project()
    content = Content(projects={project.key: project})
    assert diff_changeset(content, [("M", PAGE)], lambda p: None).projects == [project]
    deleted = diff_changeset(content, [("D", PAGE)], lambda p: None)
    assert deleted.projects == [] and "left as it is" in deleted.notes[0]


@pytest.mark.parametrize("path, key", [
    (PAGE, "movie-idea-generator"), ("content/projects/a.md", None),
    ("content/projects/a/b/c.md", None), ("content/projects/a/_draft.md", None),
])
def test_subpage_paths(path, key):
    assert subpage_project(path) == key


# ------------------------------------------------------------------ sync
def test_the_existing_page_is_found_by_title(notion_stub):
    from dataclasses import replace

    from portfolio_sync.content import Subpage
    from portfolio_sync.notion_api import Notion

    calls = []
    notion_stub.on("GET", rf"blocks/{WRITEUP}/children", list_response([block("sub", "child_page", title="Details")]))
    notion_stub.on("POST", r"pages", {"id": "made"})
    project = replace(make_project(), subpages=(Subpage("Details", "Hi.", PAGE), Subpage("Extra", "Yo.", PAGE)))

    def hook(**kwargs):
        calls.append((kwargs["page_id"], kwargs["project"].body))

    syncer = Syncer(Notion("secret", "2025-09-03", max_retries=0), None, None, Content(), dry_run=False,
                    writeup_hook=hook)
    details: list[str] = []
    syncer._sync_writeup_body(project, WRITEUP, details)
    assert calls == [(WRITEUP, project.body), ("sub", "Hi."), ("made", "Yo.")]
    assert details == ["new sub-page 'Extra'"]
