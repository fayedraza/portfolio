"""Research Papers: parsing, validation, change detection, and Notion sync."""
from __future__ import annotations

import pytest
import yaml

from notion_stub import block, list_response, mention, page, rich
from portfolio_sync.changes import ChangeSet, diff_changeset, full_changeset, offline_changes
from portfolio_sync.config import ConfigError, Settings, Target, load_settings
from portfolio_sync.content import (
    About,
    Content,
    ContentError,
    Link,
    load_content,
    parse_about,
    parse_research,
    validate,
)
from portfolio_sync.mapping import about_blocks, research_markdown
from portfolio_sync.notion_api import Notion
from portfolio_sync.report import Report
from portfolio_sync.syncer import RESEARCH_PAGE_ICON, RESEARCH_PAGE_TITLE, Syncer
from samples import ALLOWED, CAREER_DS, CONFIG_YAML, GALLERY_DS, HOME, PROJECTS

BLANK_ROW = "8" * 32
RESEARCH_PAGE = "9" * 32
PAPER_PAGE = "e" * 32

PAPER_KEY = "attention-is-all-you-need"
PAPER_PATH = f"content/research/{PAPER_KEY}.md"

PAPER_FIELDS = {
    "key": PAPER_KEY,
    "title": "Attention Is All You Need",
    "icon": "📄",
    "authors": ["Ashish Vaswani", "Noam Shazeer"],
    "venue": "NeurIPS 2017",
    "date": "2017-06-12",
    "summary": "Replaces recurrence with self-attention.",
    "url": "https://arxiv.org/abs/1706.03762",
    "code": "https://github.com/tensorflow/tensor2tensor",
    "topics": ["Transformers", "NLP"],
}

PAPER_BODY = "## Overview\n\nIntroduces the Transformer architecture.\n"


def paper_md(body: str = PAPER_BODY, **changes) -> str:
    fields = {**PAPER_FIELDS, **changes}
    fields = {k: v for k, v in fields.items() if v is not None}
    return "---\n" + yaml.safe_dump(fields, sort_keys=False, allow_unicode=True) + "---\n" + body


def make_paper(body: str = PAPER_BODY, **changes):
    key = changes.get("key", PAPER_KEY)
    return parse_research(paper_md(body=body, **changes), f"content/research/{key}.md")


def _settings(tmp_path, target: Target) -> Settings:
    return Settings(
        repo_root=tmp_path,
        notion_api_version="2025-09-03",
        model="test-model",
        targets={"staging": target},
        allowed=ALLOWED,
        token="secret",
        state_path=tmp_path / "state.json",
    )


def _run_sync(tmp_path, target: Target, content: Content, cs: ChangeSet, *, dry_run=False, hook=None) -> Report:
    report = Report("staging", target.home_url, "0" * 40, None, None, cs.full, dry_run)
    Syncer(
        Notion("secret", "2025-09-03", max_retries=0),
        _settings(tmp_path, target),
        target,
        content,
        dry_run=dry_run,
        writeup_hook=hook,
    ).run(cs, report)
    return report


# ------------------------------------------------------------------ parsing
def test_parse_research_full_and_minimal():
    full = make_paper()
    assert full.key == PAPER_KEY
    assert full.title == "Attention Is All You Need"
    assert full.authors == ("Ashish Vaswani", "Noam Shazeer")
    assert full.venue == "NeurIPS 2017"
    assert full.date == "2017-06-12"
    assert full.topics == ("Transformers", "NLP")

    minimal = parse_research("---\nkey: min-paper\ntitle: Minimal Paper\n---\n", "content/research/min-paper.md")
    assert (minimal.key, minimal.title, minimal.authors, minimal.date, minimal.body) == (
        "min-paper", "Minimal Paper", (), None, "",
    )


@pytest.mark.parametrize("raw, expected", [
    ("2024", "2024"),
    (2024, "2024"),
    ("2024-12", "2024-12"),
    ("2024-12-01", "2024-12-01"),
])
def test_research_accepts_flexible_dates(raw, expected):
    assert make_paper(date=raw).date == expected


@pytest.mark.parametrize("bad_date", ["2024-13", "2024-02-30", "Dec 2024", True])
def test_research_rejects_bad_dates(bad_date):
    with pytest.raises(ContentError, match="date must be"):
        make_paper(date=bad_date)


def test_research_rejects_unknown_field_and_duplicate_topics():
    with pytest.raises(ContentError, match="unknown field"):
        make_paper(bogus="x")
    with pytest.raises(ContentError, match="same value twice"):
        make_paper(topics=["NLP", "NLP"])


def test_load_content_and_validate_research(tmp_path):
    rdir = tmp_path / "content/research"
    rdir.mkdir(parents=True)
    (rdir / f"{PAPER_KEY}.md").write_text(paper_md(), encoding="utf-8")
    (rdir / "_draft.md").write_text("not frontmatter", encoding="utf-8")

    content, errors = load_content(tmp_path)
    assert errors == []
    assert list(content.research) == [PAPER_KEY]
    assert validate(content, ALLOWED) == []

    # Bad URL fails validate
    (rdir / f"{PAPER_KEY}.md").write_text(paper_md(url="http://arxiv.org/abs/1"), encoding="utf-8")
    content, errors = load_content(tmp_path)
    assert errors == []
    assert any("url must be an https:// URL" in e for e in validate(content, ALLOWED))


def test_load_content_rejects_key_mismatch_and_duplicate_title(tmp_path):
    rdir = tmp_path / "content/research"
    rdir.mkdir(parents=True)
    (rdir / "wrong-name.md").write_text(paper_md(), encoding="utf-8")
    (rdir / "second.md").write_text(paper_md(key="second"), encoding="utf-8")

    _, errors = load_content(tmp_path)
    assert any("must match the file name" in e for e in errors)
    assert any("title 'Attention Is All You Need' is also used by" in e for e in errors)


def test_about_accepts_research_notion_page():
    about = parse_about(
        "---\nheading: About me\nlinks:\n"
        "  - { label: Projects, notion_page: projects }\n"
        "  - { label: Research Papers, notion_page: research }\n"
        "---\nHello.\n"
    )
    target = Target("staging", HOME, PROJECTS, GALLERY_DS, CAREER_DS, research_page=RESEARCH_PAGE)
    blocks = about_blocks(about, target)
    mentions = [r["mention"]["page"]["id"] for r in blocks[-1][1] if r.get("type") == "mention"]
    assert mentions == [PROJECTS, RESEARCH_PAGE]


def test_research_markdown_renders_metadata_and_body():
    md = research_markdown(make_paper())
    assert "**Paper Review**" in md
    assert "Not Authored by Me" not in md
    assert "**Authors:** Ashish Vaswani, Noam Shazeer" in md
    assert "**Venue:** NeurIPS 2017 · **Date:** 2017-06-12" in md
    assert "**Topics:** Transformers, NLP" in md
    assert "[Paper](https://arxiv.org/abs/1706.03762)" in md
    assert "[Code](https://github.com/tensorflow/tensor2tensor)" in md
    assert "> Replaces recurrence with self-attention." in md
    assert "\n\n---\n\n## Overview" in md


# ------------------------------------------------------------------ config
def test_optional_research_page_config(tmp_path, monkeypatch):
    cfg = tmp_path / "config/notion.yaml"
    cfg.parent.mkdir()
    cfg.write_text(CONFIG_YAML, encoding="utf-8")

    assert load_settings(tmp_path).target("staging").research_page == ""

    monkeypatch.setenv("NOTION_STAGING_RESEARCH_PAGE", RESEARCH_PAGE)
    assert load_settings(tmp_path).target("staging").research_page == RESEARCH_PAGE

    monkeypatch.setenv("NOTION_STAGING_RESEARCH_PAGE", "not-an-id")
    with pytest.raises(ConfigError, match="research_page"):
        load_settings(tmp_path).target("staging")


# ----------------------------------------------------------------- changes
def test_diff_changeset_handles_research_add_delete_rename_and_gitkeep():
    paper = make_paper()
    content = Content(research={paper.key: paper})

    cs_add = diff_changeset(content, [("A", PAPER_PATH), ("A", "content/research/.gitkeep")], lambda _: None)
    assert cs_add.research == [paper]
    assert cs_add.notes == []

    cs_del = diff_changeset(Content(), [("D", PAPER_PATH)], lambda p: paper_md() if p == PAPER_PATH else None)
    assert [r.key for r in cs_del.removed_research] == [PAPER_KEY]

    cs_full = full_changeset(content)
    assert cs_full.research == [paper]
    planned = [(c.entity, c.action) for c in offline_changes(cs_full)]
    assert (f"research:{PAPER_KEY}", "create or update") in planned


# ------------------------------------------------------------------ syncer
def _about_with_research() -> About:
    return About(
        "About me",
        ("Hello.",),
        (
            Link("GitHub", url="https://github.com/u"),
            Link("Projects", notion_page="projects"),
            Link("Research Papers", notion_page="research"),
            Link("Resume", url="https://github.com/u/r.pdf"),
        ),
    )


def _home_with_old_links() -> list[dict]:
    return [
        block("h1", "heading_2", [rich("About me")]),
        block("p1", "paragraph", [rich("Hello.")]),
        block("p2", "paragraph", [
            rich("GitHub", link="https://github.com/u"),
            rich(" · "),
            mention(PROJECTS, "Projects"),
            rich(" · "),
            rich("Resume", link="https://github.com/u/r.pdf"),
        ]),
        block("db", "child_database", title="My projects"),
    ]


def _home_backlink() -> dict:
    return block("back", "paragraph", [rich("← "), mention(HOME, "Home")])


def _page_under(page_id: str, parent_id: str) -> dict:
    return {**page(page_id), "parent": {"type": "page_id", "page_id": parent_id}}


def test_about_sync_auto_creates_research_page_under_home(notion_stub, tmp_path):
    target = Target("staging", HOME, PROJECTS, GALLERY_DS, CAREER_DS)
    notion_stub.on("GET", rf"pages/{PROJECTS}", _page_under(PROJECTS, HOME))
    notion_stub.on("GET", rf"pages/{RESEARCH_PAGE}", _page_under(RESEARCH_PAGE, HOME))
    notion_stub.on("GET", rf"blocks/{HOME}/children", list_response(_home_with_old_links()))
    notion_stub.on("POST", r"pages", page(RESEARCH_PAGE))
    notion_stub.on("PATCH", r"blocks/p2", block("p2", "paragraph"))
    notion_stub.on("GET", rf"blocks/{PROJECTS}/children", list_response([block("i1", "paragraph", [rich("Intro")])]))
    notion_stub.on("GET", rf"blocks/{RESEARCH_PAGE}/children", list_response([]))

    report = _run_sync(tmp_path, target, Content(about=_about_with_research()), ChangeSet(about=True))

    assert report.errors == []
    (create,) = notion_stub.find("POST", r"pages")
    assert create.body["parent"] == {"type": "page_id", "page_id": HOME}
    assert create.body["properties"]["title"]["title"][0]["text"]["content"] == RESEARCH_PAGE_TITLE
    assert create.body["icon"] == {"type": "emoji", "emoji": RESEARCH_PAGE_ICON}

    (patch,) = notion_stub.find("PATCH", r"blocks/p2")
    mentions = [
        r["mention"]["page"]["id"]
        for r in patch.body["paragraph"]["rich_text"]
        if r.get("type") == "mention"
    ]
    assert mentions == [PROJECTS, RESEARCH_PAGE]


def test_about_sync_removes_legacy_home_backlinks_from_projects_and_research(notion_stub, tmp_path):
    target = Target("staging", HOME, PROJECTS, GALLERY_DS, CAREER_DS, research_page=RESEARCH_PAGE)
    home_blocks = _home_with_old_links()
    home_blocks[2] = block("p2", "paragraph", [
        rich("GitHub", link="https://github.com/u", bold=True),
        rich(" · "),
        mention(PROJECTS, "Projects", color="gray"),
        rich(" · "),
        mention(RESEARCH_PAGE, RESEARCH_PAGE_TITLE, color="gray"),
        rich(" · "),
        rich("Resume", link="https://github.com/u/r.pdf", bold=True),
    ])
    notion_stub.on("GET", rf"pages/{PROJECTS}", _page_under(PROJECTS, HOME))
    notion_stub.on("GET", rf"pages/{RESEARCH_PAGE}", _page_under(RESEARCH_PAGE, HOME))
    notion_stub.on("GET", rf"blocks/{HOME}/children", list_response(home_blocks))
    notion_stub.on("GET", rf"blocks/{PROJECTS}/children", list_response([_home_backlink()]))
    notion_stub.on("GET", rf"blocks/{RESEARCH_PAGE}/children", list_response([_home_backlink()]))
    notion_stub.on("DELETE", r"blocks/back", {})

    report = _run_sync(tmp_path, target, Content(about=_about_with_research()), ChangeSet(about=True))

    assert report.errors == []
    assert len(notion_stub.find("DELETE", r"blocks/back")) == 2
    assert report.changes[0].details == [
        "remove '← Home' link from 'Projects' page",
        f"remove '← Home' link from '{RESEARCH_PAGE_TITLE}' page",
    ]


def test_about_sync_dry_run_reports_research_page_creation_without_writing(notion_stub, tmp_path):
    target = Target("staging", HOME, PROJECTS, GALLERY_DS, CAREER_DS)
    notion_stub.on("GET", rf"pages/{PROJECTS}", _page_under(PROJECTS, HOME))
    notion_stub.on("GET", rf"blocks/{HOME}/children", list_response(_home_with_old_links()))
    notion_stub.on("GET", rf"blocks/{PROJECTS}/children", list_response([block("i1", "paragraph", [rich("Intro")])]))

    report = _run_sync(tmp_path, target, Content(about=_about_with_research()), ChangeSet(about=True), dry_run=True)

    assert report.errors == []
    assert notion_stub.writes() == []
    assert f"create '{RESEARCH_PAGE_TITLE}' page" in report.changes[0].details


def test_about_sync_reuses_configured_research_page_without_writes(notion_stub, tmp_path):
    target = Target("staging", HOME, PROJECTS, GALLERY_DS, CAREER_DS, research_page=RESEARCH_PAGE)
    home_blocks = _home_with_old_links()
    home_blocks[2] = block("p2", "paragraph", [
        rich("GitHub", link="https://github.com/u", bold=True),
        rich(" · "),
        mention(PROJECTS, "Projects", color="gray"),
        rich(" · "),
        mention(RESEARCH_PAGE, RESEARCH_PAGE_TITLE, color="gray"),
        rich(" · "),
        rich("Resume", link="https://github.com/u/r.pdf", bold=True),
    ])
    notion_stub.on("GET", rf"pages/{PROJECTS}", _page_under(PROJECTS, HOME))
    notion_stub.on("GET", rf"pages/{RESEARCH_PAGE}", _page_under(RESEARCH_PAGE, HOME))
    notion_stub.on("GET", rf"blocks/{HOME}/children", list_response(home_blocks))
    notion_stub.on("GET", rf"blocks/{PROJECTS}/children", list_response([block("i1", "paragraph", [rich("Intro")])]))
    notion_stub.on("GET", rf"blocks/{RESEARCH_PAGE}/children", list_response([]))

    report = _run_sync(tmp_path, target, Content(about=_about_with_research()), ChangeSet(about=True))

    assert report.errors == []
    assert report.changes[0].action == "unchanged"
    assert notion_stub.writes() == []


def test_about_sync_moves_pages_out_of_blank_row_and_archives_stubs_and_row(notion_stub, tmp_path):
    stub_id = "7" * 32
    target = Target("staging", HOME, PROJECTS, GALLERY_DS, CAREER_DS, research_page=RESEARCH_PAGE)
    home_blocks = _home_with_old_links()
    home_blocks[2] = block("p2", "paragraph", [
        rich("GitHub", link="https://github.com/u", bold=True),
        rich(" · "),
        mention(PROJECTS, "Projects", color="gray"),
        rich(" · "),
        mention(RESEARCH_PAGE, RESEARCH_PAGE_TITLE, color="gray"),
        rich(" · "),
        rich("Resume", link="https://github.com/u/r.pdf", bold=True),
    ])
    notion_stub.on("GET", rf"pages/{PROJECTS}", _page_under(PROJECTS, BLANK_ROW))
    notion_stub.on("GET", rf"pages/{RESEARCH_PAGE}", _page_under(RESEARCH_PAGE, BLANK_ROW))
    notion_stub.on("GET", rf"pages/{BLANK_ROW}", page(BLANK_ROW, {"Name": {"id": "t", "type": "title", "title": []}}))
    notion_stub.on("GET", rf"blocks/{HOME}/children", list_response(home_blocks))
    notion_stub.on("GET", rf"blocks/{PROJECTS}/children", list_response([block("i1", "paragraph", [rich("Intro")])]))
    notion_stub.on("GET", rf"blocks/{RESEARCH_PAGE}/children", list_response([]))
    notion_stub.on("GET", rf"blocks/{BLANK_ROW}/children", list_response([
        block(PROJECTS, "child_page", title="Projects"),
        block(RESEARCH_PAGE, "child_page", title=RESEARCH_PAGE_TITLE),
        block(stub_id, "child_page", title="Claude Wrapper"),
    ]))
    notion_stub.on("GET", rf"blocks/{stub_id}/children", list_response([
        block("s1", "paragraph", [rich("Full write-up: "), mention("8" * 32, "AI Agent Wrapper")]),
    ]))
    notion_stub.on("POST", rf"pages/{PROJECTS}/move", page(PROJECTS))
    notion_stub.on("POST", rf"pages/{RESEARCH_PAGE}/move", page(RESEARCH_PAGE))
    notion_stub.on("PATCH", rf"pages/{stub_id}", page(stub_id))
    notion_stub.on("PATCH", rf"pages/{BLANK_ROW}", page(BLANK_ROW))

    report = _run_sync(tmp_path, target, Content(about=_about_with_research()), ChangeSet(about=True))

    assert report.errors == []
    assert [(c.method, c.path, c.body) for c in notion_stub.writes()] == [
        ("POST", f"pages/{PROJECTS}/move", {"parent": {"type": "page_id", "page_id": HOME}}),
        ("POST", f"pages/{RESEARCH_PAGE}/move", {"parent": {"type": "page_id", "page_id": HOME}}),
        ("PATCH", f"pages/{stub_id}", {"archived": True}),
        ("PATCH", f"pages/{BLANK_ROW}", {"archived": True}),
    ]
    assert report.changes[0].details == [
        "move 'Projects' page under home page",
        f"move '{RESEARCH_PAGE_TITLE}' page under home page",
        "archive legacy stub 'Claude Wrapper'",
        "archive empty legacy gallery row",
    ]


def test_about_sync_archives_legacy_stubs_under_home_but_keeps_real_pages(notion_stub, tmp_path):
    stub_id, real_id = "7" * 32, "8" * 32
    target = Target("staging", HOME, PROJECTS, GALLERY_DS, CAREER_DS, research_page=RESEARCH_PAGE)
    home_blocks = _home_with_old_links()
    home_blocks[2] = block("p2", "paragraph", [
        rich("GitHub", link="https://github.com/u", bold=True),
        rich(" · "),
        mention(PROJECTS, "Projects", color="gray"),
        rich(" · "),
        mention(RESEARCH_PAGE, RESEARCH_PAGE_TITLE, color="gray"),
        rich(" · "),
        rich("Resume", link="https://github.com/u/r.pdf", bold=True),
    ])
    home_blocks.insert(3, block(stub_id, "child_page", title="Movie Idea Generator"))
    home_blocks.insert(4, block(real_id, "child_page", title="Notes"))
    home_blocks.insert(5, block(PROJECTS, "child_page", title="Projects"))
    home_blocks.insert(6, block(RESEARCH_PAGE, "child_page", title=RESEARCH_PAGE_TITLE))
    notion_stub.on("GET", rf"pages/{PROJECTS}", _page_under(PROJECTS, HOME))
    notion_stub.on("GET", rf"pages/{RESEARCH_PAGE}", _page_under(RESEARCH_PAGE, HOME))
    notion_stub.on("GET", rf"blocks/{HOME}/children", list_response(home_blocks))
    notion_stub.on("GET", rf"blocks/{PROJECTS}/children", list_response([block("i1", "paragraph", [rich("Intro")])]))
    notion_stub.on("GET", rf"blocks/{RESEARCH_PAGE}/children", list_response([]))
    notion_stub.on("GET", rf"blocks/{stub_id}/children", list_response([
        block("s1", "paragraph", [rich("Full write-up: "), mention("6" * 32, "Movie Idea Generator")]),
    ]))
    notion_stub.on("GET", rf"blocks/{real_id}/children", list_response([
        block("r1", "paragraph", [rich("Real notes I want to keep.")]),
    ]))
    notion_stub.on("PATCH", rf"pages/{stub_id}", page(stub_id))

    report = _run_sync(tmp_path, target, Content(about=_about_with_research()), ChangeSet(about=True))

    assert report.errors == []
    assert [(c.method, c.path, c.body) for c in notion_stub.writes()] == [
        ("PATCH", f"pages/{stub_id}", {"archived": True}),
    ]
    assert report.changes[0].details == ["archive legacy stub 'Movie Idea Generator'"]


def test_about_sync_renames_legacy_research_papers_page_to_paper_reviews(notion_stub, tmp_path):
    target = Target("staging", HOME, PROJECTS, GALLERY_DS, CAREER_DS)
    home_blocks = _home_with_old_links()
    home_blocks[2] = block("p2", "paragraph", [
        rich("GitHub", link="https://github.com/u", bold=True),
        rich(" · "),
        mention(PROJECTS, "Projects", color="gray"),
        rich(" · "),
        mention(RESEARCH_PAGE, "Research Papers", color="gray"),
        rich(" · "),
        rich("Resume", link="https://github.com/u/r.pdf", bold=True),
    ])
    home_blocks.append(block(RESEARCH_PAGE, "child_page", title="Research Papers"))
    notion_stub.on("GET", rf"pages/{PROJECTS}", _page_under(PROJECTS, HOME))
    notion_stub.on("GET", rf"pages/{RESEARCH_PAGE}", _page_under(RESEARCH_PAGE, HOME))
    notion_stub.on("GET", rf"blocks/{HOME}/children", list_response(home_blocks))
    notion_stub.on("GET", rf"blocks/{PROJECTS}/children", list_response([block("i1", "paragraph", [rich("Intro")])]))
    notion_stub.on("GET", rf"blocks/{RESEARCH_PAGE}/children", list_response([]))
    notion_stub.on("PATCH", rf"pages/{RESEARCH_PAGE}", page(RESEARCH_PAGE))

    report = _run_sync(tmp_path, target, Content(about=_about_with_research()), ChangeSet(about=True))

    assert report.errors == []
    (rename,) = notion_stub.find("PATCH", rf"pages/{RESEARCH_PAGE}")
    assert rename.body["properties"]["title"]["title"][0]["text"]["content"] == RESEARCH_PAGE_TITLE


def test_sync_creates_updates_and_archives_research_paper(notion_stub, tmp_path):
    target = Target("staging", HOME, PROJECTS, GALLERY_DS, CAREER_DS, research_page=RESEARCH_PAGE)
    paper = make_paper()
    calls: list[tuple[str, str]] = []

    def hook(*, project, page_id, **_):
        calls.append((page_id, project.body))
        return "blocks 3 added"

    # 1. Create
    notion_stub.on("GET", rf"blocks/{RESEARCH_PAGE}/children", list_response([]))
    notion_stub.on("POST", r"pages", page(PAPER_PAGE))
    report = _run_sync(
        tmp_path, target, Content(research={paper.key: paper}), ChangeSet(research=[paper]), hook=hook
    )
    assert report.errors == []
    assert report.changes[0].action == "create"
    (create,) = notion_stub.find("POST", r"pages")
    assert create.body["parent"] == {"type": "page_id", "page_id": RESEARCH_PAGE}
    assert create.body["properties"]["title"]["title"][0]["text"]["content"] == paper.title
    assert create.body["icon"] == {"type": "emoji", "emoji": "📄"}
    assert calls[0][0] == PAPER_PAGE
    assert "**Authors:** Ashish Vaswani, Noam Shazeer" in calls[0][1]
    assert "## Overview" in calls[0][1]

    # 2. Update icon when changed
    notion_stub.on(
        "GET", rf"blocks/{RESEARCH_PAGE}/children",
        list_response([block(PAPER_PAGE, "child_page", title=paper.title)]),
    )
    notion_stub.on("GET", rf"pages/{PAPER_PAGE}", page(PAPER_PAGE, icon="🧠"))
    notion_stub.on("PATCH", rf"pages/{PAPER_PAGE}", page(PAPER_PAGE, icon="📄"))
    report2 = _run_sync(
        tmp_path, target, Content(research={paper.key: paper}), ChangeSet(research=[paper]),
        hook=lambda **_: None,
    )
    assert report2.errors == []
    assert report2.changes[0].action == "update"
    assert any("icon: 🧠 → 📄" in d for d in report2.changes[0].details)

    # 3. Archive on deletion
    notion_stub.on("PATCH", rf"pages/{PAPER_PAGE}", page(PAPER_PAGE))
    report3 = _run_sync(tmp_path, target, Content(), ChangeSet(removed_research=[paper]))
    assert report3.errors == []
    assert [(c.entity, c.action) for c in report3.changes] == [(f"research:{PAPER_KEY}", "archive")]
    assert any(c.path == f"pages/{PAPER_PAGE}" and c.body == {"archived": True} for c in notion_stub.writes())


def test_full_reconcile_warns_about_unmanaged_research_child_pages(notion_stub, tmp_path):
    target = Target("staging", HOME, PROJECTS, GALLERY_DS, CAREER_DS, research_page=RESEARCH_PAGE)
    paper = make_paper()
    notion_stub.on("POST", rf"data_sources/{GALLERY_DS}/query", list_response([]))
    notion_stub.on("POST", rf"data_sources/{CAREER_DS}/query", list_response([]))
    notion_stub.on(
        "GET", rf"blocks/{RESEARCH_PAGE}/children",
        list_response([
            block(PAPER_PAGE, "child_page", title=paper.title),
            block("f" * 32, "child_page", title="Handwritten Notes"),
        ]),
    )
    notion_stub.on("GET", rf"pages/{PAPER_PAGE}", page(PAPER_PAGE, icon="📄"))

    report = _run_sync(
        tmp_path, target, Content(research={paper.key: paper}), full_changeset(Content(research={paper.key: paper})),
        hook=lambda **_: None,
    )
    assert report.errors == []
    assert notion_stub.writes() == []
    assert any("Handwritten Notes" in w and "left alone" in w for w in report.warnings)
