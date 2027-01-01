"""The resume PDF: validation, change detection, and upload to the About section."""
from __future__ import annotations

import pytest

from notion_stub import block, list_response, mention, page, rich
from portfolio_sync.changes import ChangeSet, diff_changeset
from portfolio_sync.content import About, Content, ContentError, Link, load_content, parse_about
from portfolio_sync.notion_api import Notion
from samples import HOME
from test_syncer_stub import run_sync, settings  # noqa: F401

RESUME = "content/resume/Me.pdf"
PDF = b"%PDF-1.5 new"
ABOUT = About("About me", ("Hi.",), (), RESUME)


@pytest.fixture
def home(notion_stub, settings, monkeypatch):  # noqa: F811
    """A home page with these file blocks; returns their contents by URL."""
    path = settings.repo_root / RESUME
    path.parent.mkdir(parents=True)
    path.write_bytes(PDF)
    hosted: dict[str, bytes] = {}
    monkeypatch.setattr(Notion, "download", lambda self, url: hosted[url])

    def build(label: str = "Resume", **files: bytes):
        blocks = [block("h1", "heading_2", [rich("About me")]), block("p1", "paragraph", [rich("Hi.")])]
        for name, data in files.items():
            hosted[f"https://files/{name}"] = data
            blocks.append(block(name, "file", type="file", name=label,
                                file={"url": f"https://files/{name}"}))
        blocks.append(block("db", "child_database", title="My projects"))
        notion_stub.on("GET", rf"blocks/{HOME}/children", list_response(blocks))
        notion_stub.on("POST", r"file_uploads", {"id": "up1", "status": "pending"})
        notion_stub.on("POST", r"file_uploads/up1/send", {"id": "up1", "status": "uploaded"})
        notion_stub.on("PATCH", rf"blocks/{HOME}/children", list_response([{"id": "new"}]))
        notion_stub.on("PATCH", r"blocks/old", {"id": "old"})
        notion_stub.on("DELETE", r"blocks/.+", {})
        return notion_stub

    return build


def _sync(settings, about=ABOUT, **kwargs):  # noqa: F811
    report = run_sync(settings, Content(about=about), ChangeSet(about=True), **kwargs)
    assert report.errors == []
    return report.changes[0]


def test_first_resume_is_uploaded_under_the_text(home, settings):  # noqa: F811
    stub = home()
    change = _sync(settings)
    create, send, attach = stub.writes()
    assert create.body == {"filename": "Me.pdf", "content_type": "application/pdf"}
    assert PDF in send.body and b'filename="Me.pdf"' in send.body
    assert attach.body["after"] == "p1"
    assert attach.body["children"][0]["file"] == {
        "type": "file_upload", "file_upload": {"id": "up1"}, "name": "Resume",
    }
    assert change.details == ["add resume: Me.pdf"]


@pytest.mark.parametrize("label", ["Resume", "Resume.pdf"])
def test_unchanged_resume_makes_no_writes(home, settings, label):  # noqa: F811
    stub = home(label, old=PDF)
    assert _sync(settings).action == "unchanged"
    assert stub.writes() == []


def test_same_resume_with_another_name_is_renamed_in_place(home, settings):  # noqa: F811
    stub = home("Me.pdf", old=PDF)
    assert _sync(settings).details == ["rename resume: Me.pdf → Resume"]
    [rename] = stub.writes()
    assert (rename.method, rename.path) == ("PATCH", "blocks/old")
    assert rename.body == {"file": {"name": "Resume"}}


def test_dry_run_reports_the_rename_without_writing(home, settings):  # noqa: F811
    stub = home("Me.pdf", old=PDF)
    assert _sync(settings, dry_run=True).details == ["rename resume: Me.pdf → Resume"]
    assert stub.writes() == []


def test_new_resume_is_added_before_the_old_one_is_removed(home, settings):  # noqa: F811
    stub = home(old=b"%PDF-1.5 old")
    assert _sync(settings).details == ["replace resume: Me.pdf"]
    assert [c.method for c in stub.writes()] == ["POST", "POST", "PATCH", "DELETE"]
    assert stub.writes()[-1].path == "blocks/old"


def test_removing_the_resume_removes_the_file(home, settings):  # noqa: F811
    stub = home(old=PDF)
    _sync(settings, About("About me", ("Hi.",), ()))
    assert [(c.method, c.path) for c in stub.writes()] == [("DELETE", "blocks/old")]


def test_dry_run_uploads_nothing(home, settings):  # noqa: F811
    stub = home()
    assert _sync(settings, dry_run=True).details == ["add resume: Me.pdf"]
    assert stub.writes() == []


def test_replacing_only_the_pdf_counts_as_a_change():
    assert diff_changeset(Content(about=ABOUT), [("M", RESUME)], lambda p: None).about
    assert not diff_changeset(Content(about=ABOUT), [("A", "content/resume/Other.pdf")], lambda p: None).about


@pytest.mark.parametrize("path", ["resume.pdf", "content/resume/me.docx", "content/resume/../../x.pdf", "/etc/x.pdf"])
def test_resume_must_be_a_pdf_in_its_folder(path):
    with pytest.raises(ContentError, match="resume must be a PDF"):
        parse_about(f"---\nheading: Hi\nresume: {path}\n---\nText.\n")


@pytest.mark.parametrize("data, problem", [(None, "not found"), (b"hello", "not a PDF"), (PDF, None)])
def test_the_resume_file_is_checked(tmp_path, data, problem):
    (tmp_path / "content/resume").mkdir(parents=True)
    (tmp_path / "content/about.md").write_text(f"---\nheading: Hi\nresume: {RESUME}\n---\nText.\n")
    if data is not None:
        (tmp_path / RESUME).write_bytes(data)
    _, errors = load_content(tmp_path)
    assert (problem in errors[0]) if problem else errors == []


def test_switching_the_text_to_bullets_keeps_the_resume_below_it(home, settings):  # noqa: F811
    stub = home("Resume", old=PDF)
    stub.on("DELETE", r"blocks/p1", {})
    _sync(settings, About("About me", ("- One.", "- Two."), (), RESUME))
    add, remove = sorted(stub.writes(), key=lambda c: c.method == "DELETE")
    assert add.body["after"] == "h1"
    assert [b["type"] for b in add.body["children"]] == ["bulleted_list_item"] * 2
    assert remove.path == "blocks/p1"


def test_validate_rejects_resume_in_links():
    from portfolio_sync.content import validate
    from samples import ALLOWED

    for bad_url in (
        "https://github.com/u/repo/blob/main/content/resume/Me.pdf",
        "https://raw.githubusercontent.com/u/repo/main/content/resume/Me.pdf",
        "https://fayedraza.github.io/portfolio/resume",
    ):
        about = parse_about(
            "---\nheading: About Me\nlinks:\n"
            f"  - {{ label: Resume, url: '{bad_url}' }}\n"
            "---\nHello.\n"
        )
        errors = validate(Content(about=about), ALLOWED)
        assert len(errors) == 1
        assert "Resume" in errors[0]

    good = parse_about(
        "---\nheading: About Me\nlinks:\n"
        "  - { label: Resume, url: 'https://fayedraza.github.io/portfolio/Me.pdf' }\n"
        "---\nHello.\n"
    )
    assert validate(Content(about=good), ALLOWED) == []


def test_load_content_requires_resume_field_when_pdf_exists(tmp_path):
    (tmp_path / "content/resume").mkdir(parents=True)
    (tmp_path / RESUME).write_bytes(PDF)
    (tmp_path / "content/about.md").write_text("---\nheading: Hi\n---\nText.\n")
    _, errors = load_content(tmp_path)
    assert len(errors) == 1
    assert "resume" in errors[0] and RESUME in errors[0]


def test_validate_allows_resume_notion_page_with_pdf_and_rejects_without_pdf():
    from portfolio_sync.content import validate
    from samples import ALLOWED

    good = parse_about(
        "---\nheading: About Me\nlinks:\n"
        "  - { label: Resume, notion_page: resume }\n"
        f"resume: {RESUME}\n---\nHello.\n"
    )
    assert validate(Content(about=good), ALLOWED) == []

    missing_pdf = parse_about(
        "---\nheading: About Me\nlinks:\n"
        "  - { label: Resume, notion_page: resume }\n"
        "---\nHello.\n"
    )
    errors = validate(Content(about=missing_pdf), ALLOWED)
    assert len(errors) == 1
    assert "notion_page: resume" in errors[0]


def test_resume_page_creates_embedded_pdf_mentions_inline_and_removes_home_file(notion_stub, settings, monkeypatch):  # noqa: F811
    resume_page = "9" * 32
    path = settings.repo_root / RESUME
    path.parent.mkdir(parents=True)
    path.write_bytes(PDF)
    about = About(
        "About Me",
        ("Hi.",),
        (
            Link("GitHub", url="https://github.com/u"),
            Link("Resume", notion_page="resume"),
            Link("Email", url="mailto:u@example.com"),
        ),
        RESUME,
    )
    blocks = [
        block("h1", "heading_2", [rich("About Me")]),
        block("p1", "paragraph", [rich("Hi.")]),
        block("p2", "paragraph", [rich("GitHub", link="https://github.com/u")]),
        block("old_file", "file", type="file", name="Resume.pdf", file={"url": "https://files/old"}),
        block("db", "child_database", title="My projects"),
    ]
    notion_stub.on("GET", rf"blocks/{HOME}/children", list_response(blocks))
    notion_stub.on("POST", r"pages", page(resume_page))
    notion_stub.on("GET", rf"blocks/{resume_page}/children", list_response([]))
    notion_stub.on("POST", r"file_uploads", {"id": "up1", "status": "pending"})
    notion_stub.on("POST", r"file_uploads/up1/send", {"id": "up1", "status": "uploaded"})
    notion_stub.on("PATCH", rf"blocks/{resume_page}/children", list_response([{"id": "pdf1"}]))
    notion_stub.on("PATCH", r"blocks/p2", block("p2", "paragraph"))
    notion_stub.on("DELETE", r"blocks/old_file", {})

    change = _sync(settings, about)

    assert "create 'Resume' page" in change.details
    assert "add resume: Me.pdf" in change.details
    assert "remove 1 file(s)" in change.details
    (created_page,) = notion_stub.find("POST", r"pages")
    assert created_page.body["parent"] == {"type": "page_id", "page_id": HOME}
    assert created_page.body["properties"]["title"]["title"][0]["text"]["content"] == "Resume"
    assert created_page.body["icon"] == {"type": "emoji", "emoji": "📋"}
    (append_pdf,) = notion_stub.find("PATCH", rf"blocks/{resume_page}/children")
    assert append_pdf.body["children"] == [{
        "object": "block",
        "type": "pdf",
        "pdf": {"type": "file_upload", "file_upload": {"id": "up1"}},
    }]
    (patch_links,) = notion_stub.find("PATCH", r"blocks/p2")
    mentions = [
        r["mention"]["page"]["id"]
        for r in patch_links.body["paragraph"]["rich_text"]
        if r.get("type") == "mention"
    ]
    assert mentions == [resume_page]
    assert [c.path for c in notion_stub.find("DELETE", r"blocks/.+")] == ["blocks/old_file"]


def test_resume_page_is_idempotent_when_pdf_matches(notion_stub, settings, monkeypatch):  # noqa: F811
    resume_page = "9" * 32
    path = settings.repo_root / RESUME
    path.parent.mkdir(parents=True)
    path.write_bytes(PDF)
    monkeypatch.setattr(Notion, "download", lambda self, url: PDF)
    about = About(
        "About Me",
        ("Hi.",),
        (
            Link("GitHub", url="https://github.com/u"),
            Link("Resume", notion_page="resume"),
        ),
        RESUME,
    )
    blocks = [
        block("h1", "heading_2", [rich("About Me")]),
        block("p1", "paragraph", [rich("Hi.")]),
        block("p2", "paragraph", [
            rich("GitHub", link="https://github.com/u", bold=True),
            rich(" · "),
            mention(resume_page, "Resume", color="gray"),
        ]),
        block("db", "child_database", title="My projects"),
        block(resume_page, "child_page", title="Resume"),
    ]
    notion_stub.on("GET", rf"blocks/{HOME}/children", list_response(blocks))
    notion_stub.on(
        "GET", rf"blocks/{resume_page}/children",
        list_response([block("pdf1", "pdf", type="file", file={"url": "https://files/resume.pdf"})]),
    )

    change = _sync(settings, about)

    assert change.action == "unchanged"
    assert notion_stub.writes() == []


def test_resume_page_replaces_pdf_when_bytes_change(notion_stub, settings, monkeypatch):  # noqa: F811
    resume_page = "9" * 32
    path = settings.repo_root / RESUME
    path.parent.mkdir(parents=True)
    path.write_bytes(PDF)
    monkeypatch.setattr(Notion, "download", lambda self, url: b"%PDF-1.4 old")
    about = About("About Me", ("Hi.",), (Link("Resume", notion_page="resume"),), RESUME)
    blocks = [
        block("h1", "heading_2", [rich("About Me")]),
        block("p1", "paragraph", [rich("Hi.")]),
        block("p2", "paragraph", [mention(resume_page, "Resume", color="gray")]),
        block("db", "child_database", title="My projects"),
        block(resume_page, "child_page", title="Resume"),
    ]
    notion_stub.on("GET", rf"blocks/{HOME}/children", list_response(blocks))
    notion_stub.on(
        "GET", rf"blocks/{resume_page}/children",
        list_response([block("old_pdf", "pdf", type="file", file={"url": "https://files/old.pdf"})]),
    )
    notion_stub.on("POST", r"file_uploads", {"id": "up2", "status": "pending"})
    notion_stub.on("POST", r"file_uploads/up2/send", {"id": "up2", "status": "uploaded"})
    notion_stub.on("PATCH", rf"blocks/{resume_page}/children", list_response([{"id": "new_pdf"}]))
    notion_stub.on("DELETE", r"blocks/old_pdf", {})

    change = _sync(settings, about)

    assert change.details == ["replace resume: Me.pdf"]
    assert [(c.method, c.path) for c in notion_stub.writes()] == [
        ("POST", "file_uploads"),
        ("POST", "file_uploads/up2/send"),
        ("PATCH", f"blocks/{resume_page}/children"),
        ("DELETE", "blocks/old_pdf"),
    ]


def test_direct_pdf_resume_link_archives_unused_resume_child_page(notion_stub, settings):  # noqa: F811
    old_resume_page = "9" * 32
    about = About(
        "About Me",
        ("Hi.",),
        (Link("Resume", url="https://fayedraza.github.io/portfolio/Me.pdf", icon="📋"),),
    )
    blocks = [
        block("h1", "heading_2", [rich("About Me")]),
        block("p1", "paragraph", [rich("Hi.")]),
        block("p2", "paragraph", [rich("📋 "), rich("Resume", link="https://fayedraza.github.io/portfolio/Me.pdf", bold=True)]),
        block("db", "child_database", title="My projects"),
        block(old_resume_page, "child_page", title="Resume"),
    ]
    notion_stub.on("GET", rf"blocks/{HOME}/children", list_response(blocks))
    notion_stub.on("PATCH", rf"pages/{old_resume_page}", page(old_resume_page))

    change = _sync(settings, about)

    assert change.details == ["archive unused 'Resume' page"]
    assert [(c.method, c.path, c.body) for c in notion_stub.writes()] == [
        ("PATCH", f"pages/{old_resume_page}", {"archived": True}),
    ]
