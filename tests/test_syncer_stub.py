"""Syncer end to end through the real notion-client and the stubbed HTTP layer."""
from __future__ import annotations

import pytest

from notion_stub import (
    api_error, block, list_response, mention, page, response_properties, rich, titled_page,
)
from portfolio_sync.changes import ChangeSet, full_changeset
from portfolio_sync.config import Settings, Target
from portfolio_sync.content import About, Content, parse_career
from portfolio_sync.mapping import career_properties, project_properties
from portfolio_sync.notion_api import Notion
from portfolio_sync.report import Report
from portfolio_sync.syncer import Syncer
from samples import (
    CAREER_DS, GALLERY_DS, HOME, PROJECTS, ROW, ROW2, WRITEUP,
    career_entry, career_yaml, make_project,
)

TARGET = Target("staging", HOME, PROJECTS, GALLERY_DS, CAREER_DS)


@pytest.fixture
def settings(tmp_path):
    return Settings(
        repo_root=tmp_path, notion_api_version="2025-09-03", model="test-model",
        targets={"staging": TARGET}, allowed={}, token="secret", state_path=tmp_path / "state.json",
    )


def run_sync(settings, content, cs, *, dry_run=False):
    report = Report("staging", TARGET.home_url, "0" * 40, None, None, False, dry_run)
    Syncer(Notion("secret", "2025-09-03", max_retries=0), settings, TARGET, content,
           dry_run=dry_run).run(cs, report)
    return report


def standard_row_body(writeup_id: str) -> dict:
    return block("rb1", "paragraph", [rich("Full write-up: "), mention(writeup_id)])


def project_content(project) -> Content:
    return Content(projects={project.key: project})


def test_dry_run_create_writes_nothing(notion_stub, settings):
    p = make_project()
    notion_stub.on("POST", rf"data_sources/{GALLERY_DS}/query", list_response([]))
    notion_stub.on("GET", rf"blocks/{PROJECTS}/children", list_response([]))

    report = run_sync(settings, project_content(p), ChangeSet(projects=[p]), dry_run=True)

    assert report.errors == []
    (change,) = report.changes
    assert (change.entity, change.action) == (f"project:{p.key}", "create")
    assert any("will be created" in d for d in change.details)
    assert notion_stub.writes() == []


def test_create_project_creates_writeup_then_row(notion_stub, settings):
    p = make_project()
    notion_stub.on("POST", rf"data_sources/{GALLERY_DS}/query", list_response([]))
    notion_stub.on("GET", rf"blocks/{PROJECTS}/children", list_response([]))
    notion_stub.on(
        "POST", r"pages",
        lambda call: page(WRITEUP) if call.body["parent"]["type"] == "page_id" else page(ROW),
    )
    notion_stub.on("GET", rf"pages/{WRITEUP}", titled_page(WRITEUP, p.writeup_title, p.icon))

    report = run_sync(settings, project_content(p), ChangeSet(projects=[p]))

    assert report.errors == []
    writeup_call, row_call = notion_stub.find("POST", r"pages")
    assert writeup_call.body["parent"] == {"type": "page_id", "page_id": PROJECTS}
    assert writeup_call.body["properties"]["title"]["title"][0]["text"]["content"] == p.writeup_title
    assert row_call.body["parent"] == {"type": "data_source_id", "data_source_id": GALLERY_DS}
    assert row_call.body["properties"]["Key"]["rich_text"][0]["text"]["content"] == p.key
    row_body = row_call.body["children"][0]["paragraph"]["rich_text"]
    assert row_body[0]["text"]["content"] == "Full write-up: "
    assert row_body[1]["mention"]["page"]["id"] == WRITEUP
    assert notion_stub.find("PATCH", r".*") == []  # write-up title and icon already match


def test_unchanged_row_is_left_alone(notion_stub, settings):
    p = make_project()
    row = page(ROW, response_properties(project_properties(p)), icon=p.icon)
    notion_stub.on("POST", rf"data_sources/{GALLERY_DS}/query", list_response([row]))
    notion_stub.on("GET", rf"blocks/{ROW}/children", list_response([standard_row_body(WRITEUP)]))
    notion_stub.on("GET", rf"pages/{WRITEUP}", titled_page(WRITEUP, p.writeup_title, p.icon))

    report = run_sync(settings, project_content(p), ChangeSet(projects=[p]))

    assert report.errors == []
    (change,) = report.changes
    assert (change.action, change.details) == ("unchanged", [])
    assert notion_stub.writes() == []


def test_unkeyed_row_matched_by_github_url_gets_key(notion_stub, settings):
    p = make_project()
    props = project_properties(p)
    props["Key"] = {"rich_text": []}
    props["GitHub"] = {"url": p.github + "/"}
    row = page(ROW, response_properties(props), icon=p.icon)
    notion_stub.on("POST", rf"data_sources/{GALLERY_DS}/query", list_response([row]))
    notion_stub.on("GET", rf"blocks/{ROW}/children", list_response([standard_row_body(WRITEUP)]))
    notion_stub.on("GET", rf"pages/{WRITEUP}", titled_page(WRITEUP, p.writeup_title, p.icon))
    notion_stub.on("PATCH", rf"pages/{ROW}", page(ROW))

    report = run_sync(settings, project_content(p), ChangeSet(projects=[p]))

    assert report.errors == []
    (change,) = report.changes
    assert change.action == "update"
    assert "matched an existing row by GitHub URL" in change.details[0]
    (patch,) = notion_stub.find("PATCH", r"pages/.*")
    assert patch.path == f"pages/{ROW}"
    assert patch.body["properties"]["Key"]["rich_text"][0]["text"]["content"] == p.key
    assert "icon" not in patch.body
    assert notion_stub.find("POST", r"pages") == []


def test_blank_row_is_reported_and_never_touched(notion_stub, settings):
    p = make_project()
    blank = page("b" * 32, {"Name": {"id": "titl", "type": "title", "title": []}})
    notion_stub.on("POST", rf"data_sources/{GALLERY_DS}/query", list_response([blank]))
    notion_stub.on("GET", rf"blocks/{PROJECTS}/children", list_response([]))

    report = run_sync(settings, project_content(p), ChangeSet(projects=[p]), dry_run=True)

    assert any("blank row" in w for w in report.warnings)
    assert report.changes[0].action == "create"


def test_full_reconcile_archives_keyed_orphans_only(notion_stub, settings):
    orphan = parse_career(career_yaml([career_entry(key="old-job")]))[0]
    unkeyed_props = career_properties(orphan)
    unkeyed_props["Key"] = {"rich_text": []}
    unkeyed_props["Name"] = {"title": [{"type": "text", "text": {"content": "Hand-made row"}}]}
    notion_stub.on("POST", rf"data_sources/{GALLERY_DS}/query", list_response([]))
    notion_stub.on(
        "POST", rf"data_sources/{CAREER_DS}/query",
        list_response([
            page(ROW, response_properties(career_properties(orphan))),
            page(ROW2, response_properties(unkeyed_props)),
        ]),
    )
    notion_stub.on("PATCH", rf"pages/{ROW}", page(ROW))

    report = run_sync(settings, Content(), full_changeset(Content()))

    assert report.errors == []
    assert [(c.entity, c.action) for c in report.changes] == [("career:old-job", "archive")]
    (archive,) = notion_stub.writes()
    assert (archive.path, archive.body) == (f"pages/{ROW}", {"archived": True})
    assert any("Hand-made row" in w and "no Key" in w for w in report.warnings)


def _home_blocks(*paragraphs: str) -> list[dict]:
    blocks = [block("h1", "heading_2", [rich("About me")])]
    blocks += [block(f"p{i + 1}", "paragraph", [rich(t)]) for i, t in enumerate(paragraphs)]
    blocks.append(block("db", "child_database", title="My projects"))
    return blocks


def test_about_updates_only_the_changed_paragraph(notion_stub, settings):
    about = About("About me", ("I build things.", "New text."), ())
    notion_stub.on("GET", rf"blocks/{HOME}/children",
                   list_response(_home_blocks("I build things.", "Old text.")))
    notion_stub.on("PATCH", r"blocks/p2", block("p2", "paragraph"))

    report = run_sync(settings, Content(about=about), ChangeSet(about=True))

    assert report.errors == []
    (write,) = notion_stub.writes()
    assert write.path == "blocks/p2"
    assert write.body["paragraph"]["rich_text"][0]["text"]["content"] == "New text."
    assert report.changes[0].action == "update"


def test_about_appends_new_paragraph_after_last_managed_block(notion_stub, settings):
    about = About("About me", ("I build things.", "Second paragraph."), ())
    notion_stub.on("GET", rf"blocks/{HOME}/children", list_response(_home_blocks("I build things.")))
    notion_stub.on("PATCH", rf"blocks/{HOME}/children", list_response([{"id": "new1"}]))

    report = run_sync(settings, Content(about=about), ChangeSet(about=True))

    assert report.errors == []
    (write,) = notion_stub.writes()
    assert write.body["after"] == "p1"
    assert write.body["children"][0]["paragraph"]["rich_text"][0]["text"]["content"] == "Second paragraph."


def test_one_failing_entity_does_not_stop_the_others(notion_stub, settings):
    entries = parse_career(career_yaml([career_entry(key="first-job"), career_entry(key="second-job")]))
    notion_stub.on("POST", rf"data_sources/{CAREER_DS}/query", list_response([]))
    notion_stub.on("POST", r"pages", api_error(400, "validation_error", "bad property"), page(ROW))

    report = run_sync(settings, Content(career={e.key: e for e in entries}), ChangeSet(career=entries))

    assert len(report.errors) == 1
    assert report.errors[0].startswith("career:first-job")
    assert len(notion_stub.find("POST", r"pages")) == 2
    assert ("career:second-job", "create") in [(c.entity, c.action) for c in report.changes]
