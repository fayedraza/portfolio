"""Syncer end to end through the real notion-client and the stubbed HTTP layer."""
from __future__ import annotations

import pytest

from notion_stub import (
    api_error, block, data_source, database, list_response, mention, page, response_properties, rich,
)
from portfolio_sync.changes import ChangeSet, full_changeset
from portfolio_sync.config import Settings, Target
from portfolio_sync.content import About, Content, Link, parse_career
from portfolio_sync.mapping import career_properties, project_properties
from portfolio_sync.notion_api import Notion
from portfolio_sync.report import Report
from portfolio_sync.syncer import Syncer
from samples import (
    CAREER_DS, GALLERY_DB, GALLERY_DS, HOME, PROJECTS, ROW, ROW2, WRITEUP,
    career_entry, career_yaml, make_project,
)

TARGET = Target("staging", HOME, PROJECTS, GALLERY_DS, CAREER_DS)


@pytest.fixture
def settings(tmp_path):
    return Settings(
        repo_root=tmp_path, notion_api_version="2025-09-03", model="test-model",
        targets={"staging": TARGET}, allowed={}, token="secret", state_path=tmp_path / "state.json",
    )


def run_sync(settings, content, cs, *, dry_run=False, hook=None):
    report = Report("staging", TARGET.home_url, "0" * 40, None, None, False, dry_run)
    Syncer(Notion("secret", "2025-09-03", max_retries=0), settings, TARGET, content,
           dry_run=dry_run, writeup_hook=hook).run(cs, report)
    return report


def linked_row_body(writeup_id: str) -> dict:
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
    assert notion_stub.writes() == []


def body_calls(calls):
    """A write-up hook that records which page each body goes to."""
    return lambda *, project, page_id, **_: calls.append((page_id, project.body))


def linked(row_id: str, block_id: str = "link") -> dict:
    return block(block_id, "bulleted_list_item", [mention(row_id)])


def stub_row(notion_stub, p, *, body, listed=()):
    row = page(ROW, response_properties(project_properties(p)), icon=p.icon)
    notion_stub.on("POST", rf"data_sources/{GALLERY_DS}/query", list_response([row]))
    notion_stub.on("GET", rf"blocks/{ROW}/children", list_response(body))
    notion_stub.on("GET", rf"blocks/{PROJECTS}/children", list_response(list(listed)))


WRITTEN = [block("h", "heading_2", [rich("What Is It?")])]


def test_a_new_project_is_one_card_with_its_writeup_inside(notion_stub, settings):
    p, calls = make_project(), []
    notion_stub.on("POST", rf"data_sources/{GALLERY_DS}/query", list_response([]))
    notion_stub.on("GET", rf"blocks/{PROJECTS}/children", list_response([]))
    notion_stub.on("POST", r"pages", page(ROW))
    notion_stub.on("PATCH", rf"blocks/{PROJECTS}/children", list_response([{"id": "new"}]))

    report = run_sync(settings, project_content(p), ChangeSet(projects=[p]), hook=body_calls(calls))

    assert report.errors == []
    (row_call,) = notion_stub.find("POST", r"pages")
    assert row_call.body["parent"] == {"type": "data_source_id", "data_source_id": GALLERY_DS}
    assert row_call.body["properties"]["Key"]["rich_text"][0]["text"]["content"] == p.key
    assert calls == [(ROW, p.body)]
    (link,) = notion_stub.find("PATCH", r"blocks/.*")
    (item,) = link.body["children"]
    assert item["bulleted_list_item"]["rich_text"][0]["mention"]["page"]["id"] == ROW


def test_unchanged_card_is_left_alone(notion_stub, settings):
    p, calls = make_project(), []
    stub_row(notion_stub, p, body=WRITTEN, listed=[linked(ROW)])

    report = run_sync(settings, project_content(p), ChangeSet(projects=[p]), hook=body_calls(calls))

    assert report.errors == []
    (change,) = report.changes
    assert (change.action, change.details) == ("unchanged", [])
    assert calls == [(ROW, p.body)]
    assert notion_stub.writes() == []


def test_a_card_that_only_links_to_its_writeup_keeps_working(notion_stub, settings):
    p, calls = make_project(), []
    stub_row(notion_stub, p, body=[linked_row_body(WRITEUP)])

    report = run_sync(settings, project_content(p), ChangeSet(projects=[p]), hook=body_calls(calls))

    assert report.errors == []
    assert calls == [(WRITEUP, p.body)]
    assert notion_stub.writes() == []


def test_a_mention_inside_a_real_writeup_is_not_a_link_card(notion_stub, settings):
    p, calls = make_project(), []
    stub_row(notion_stub, p, body=[*WRITTEN, linked_row_body(WRITEUP)], listed=[linked(ROW)])
    run_sync(settings, project_content(p), ChangeSet(projects=[p]), hook=body_calls(calls))
    assert calls == [(ROW, p.body)]


def test_dry_run_reports_a_missing_projects_link(notion_stub, settings):
    p = make_project()
    stub_row(notion_stub, p, body=WRITTEN)
    report = run_sync(settings, project_content(p), ChangeSet(projects=[p]), dry_run=True)
    assert report.changes[0].details == ["add a link on the Projects page"]
    assert notion_stub.writes() == []


def test_removing_a_project_archives_the_card_and_its_link(notion_stub, settings):
    p = make_project()
    stub_row(notion_stub, p, body=WRITTEN, listed=[linked(ROW)])
    notion_stub.on("PATCH", rf"pages/{ROW}", page(ROW))
    notion_stub.on("DELETE", r"blocks/link", {})
    report = run_sync(settings, Content(), ChangeSet(removed_projects=[p]))
    assert report.errors == []
    assert [(c.method, c.path) for c in notion_stub.writes()] == [("PATCH", f"pages/{ROW}"), ("DELETE", "blocks/link")]


def test_unkeyed_row_matched_by_github_url_gets_key(notion_stub, settings):
    p = make_project()
    props = project_properties(p)
    props["Key"] = {"rich_text": []}
    props["GitHub"] = {"url": p.github + "/"}
    stub_row(notion_stub, p, body=WRITTEN, listed=[linked(ROW)])
    notion_stub.on("POST", rf"data_sources/{GALLERY_DS}/query",
                   list_response([page(ROW, response_properties(props), icon=p.icon)]))
    notion_stub.on("PATCH", rf"pages/{ROW}", page(ROW))

    report = run_sync(settings, project_content(p), ChangeSet(projects=[p]))

    assert report.errors == []
    (change,) = report.changes
    assert change.action == "update"
    assert "matched an existing row by GitHub URL" in change.details[0]
    (patch,) = notion_stub.find("PATCH", r"pages/.*")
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


def _stub_gallery_metadata(
    notion_stub,
    *,
    db_title: str = "My Projects",
    ds_title: str = "My Projects",
    icon: str | None = "🗂️",
    database_id: str | None = GALLERY_DB,
) -> None:
    notion_stub.on(
        "GET", rf"data_sources/{GALLERY_DS}",
        data_source(GALLERY_DS, ds_title, database_id=database_id),
    )
    if database_id:
        notion_stub.on("GET", rf"databases/{database_id}", database(database_id, db_title, icon=icon))


def test_full_reconcile_archives_keyed_orphans_only(notion_stub, settings):
    orphan = parse_career(career_yaml([career_entry(key="old-job")]))[0]
    unkeyed_props = career_properties(orphan)
    unkeyed_props["Key"] = {"rich_text": []}
    unkeyed_props["Name"] = {"title": [{"type": "text", "text": {"content": "Hand-made row"}}]}
    _stub_gallery_metadata(notion_stub)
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


def test_full_reconcile_updates_gallery_title_and_icon(notion_stub, settings):
    _stub_gallery_metadata(notion_stub, db_title="My projects", ds_title="My projects", icon=None)
    notion_stub.on("POST", rf"data_sources/{GALLERY_DS}/query", list_response([]))
    notion_stub.on("POST", rf"data_sources/{CAREER_DS}/query", list_response([]))
    notion_stub.on("PATCH", rf"databases/{GALLERY_DB}", database(GALLERY_DB, "My Projects", icon="🗂️"))
    notion_stub.on("PATCH", rf"data_sources/{GALLERY_DS}", data_source(GALLERY_DS, "My Projects", database_id=GALLERY_DB))

    report = run_sync(settings, Content(), full_changeset(Content()))

    assert report.errors == []
    assert [(c.entity, c.action) for c in report.changes] == [("gallery", "update")]
    assert report.changes[0].details == ["title: 'My projects' → 'My Projects'", "icon: (none) → 🗂️"]
    (db_patch,) = notion_stub.find("PATCH", rf"databases/{GALLERY_DB}")
    assert db_patch.body["title"][0]["text"]["content"] == "My Projects"
    assert db_patch.body["icon"] == {"type": "emoji", "emoji": "🗂️"}
    (ds_patch,) = notion_stub.find("PATCH", rf"data_sources/{GALLERY_DS}")
    assert ds_patch.body["title"][0]["text"]["content"] == "My Projects"


def test_full_reconcile_sets_only_gallery_icon_when_title_already_matches(notion_stub, settings):
    _stub_gallery_metadata(notion_stub, db_title="My Projects", ds_title="My Projects", icon=None)
    notion_stub.on("POST", rf"data_sources/{GALLERY_DS}/query", list_response([]))
    notion_stub.on("POST", rf"data_sources/{CAREER_DS}/query", list_response([]))
    notion_stub.on("PATCH", rf"databases/{GALLERY_DB}", database(GALLERY_DB, "My Projects", icon="🗂️"))

    report = run_sync(settings, Content(), full_changeset(Content()))

    assert report.errors == []
    assert [(c.entity, c.action) for c in report.changes] == [("gallery", "update")]
    assert report.changes[0].details == ["icon: (none) → 🗂️"]
    (db_patch,) = notion_stub.find("PATCH", rf"databases/{GALLERY_DB}")
    assert db_patch.body == {"icon": {"type": "emoji", "emoji": "🗂️"}}
    assert notion_stub.find("PATCH", rf"data_sources/{GALLERY_DS}") == []


def test_full_reconcile_gallery_database_is_idempotent_with_variation_selector(notion_stub, settings):
    _stub_gallery_metadata(notion_stub, db_title="My Projects", ds_title="My Projects", icon="🗂")
    notion_stub.on("POST", rf"data_sources/{GALLERY_DS}/query", list_response([]))
    notion_stub.on("POST", rf"data_sources/{CAREER_DS}/query", list_response([]))

    report = run_sync(settings, Content(), full_changeset(Content()))

    assert report.errors == []
    assert report.changes == []
    assert notion_stub.writes() == []


def test_full_reconcile_gallery_database_dry_run_writes_nothing(notion_stub, settings):
    _stub_gallery_metadata(notion_stub, db_title="My projects", ds_title="My projects", icon=None)
    notion_stub.on("POST", rf"data_sources/{GALLERY_DS}/query", list_response([]))
    notion_stub.on("POST", rf"data_sources/{CAREER_DS}/query", list_response([]))

    report = run_sync(settings, Content(), full_changeset(Content()), dry_run=True)

    assert report.errors == []
    assert [(c.entity, c.action) for c in report.changes] == [("gallery", "update")]
    assert report.changes[0].details == ["title: 'My projects' → 'My Projects'", "icon: (none) → 🗂️"]
    assert notion_stub.writes() == []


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


def test_about_resolves_custom_emojis_and_warns_when_missing(notion_stub, settings):
    gh_id = "45ce454c-d427-4f53-9489-e5d0f3d1db6b"
    about = About(
        "About me",
        ("I build things.",),
        (
            Link("GitHub", url="https://github.com/u", icon=":github:"),
            Link("LinkedIn", url="https://www.linkedin.com/in/u", icon=":linkedin:"),
        ),
    )
    notion_stub.on("GET", r"custom_emojis", list_response([{"id": gh_id, "name": "github", "url": "https://img"}]))
    notion_stub.on("GET", rf"blocks/{HOME}/children", list_response(_home_blocks("I build things.", "Old links")))
    notion_stub.on("PATCH", r"blocks/p2", block("p2", "paragraph"))

    report = run_sync(settings, Content(about=about), ChangeSet(about=True))

    assert report.errors == []
    assert any(":linkedin:" in w for w in report.warnings)
    (write,) = notion_stub.writes()
    runs = write.body["paragraph"]["rich_text"]
    assert runs[0] == {"type": "mention", "mention": {"type": "custom_emoji", "custom_emoji": {"id": gh_id}}}
    assert runs[2]["text"] == {"content": "GitHub", "link": {"url": "https://github.com/u"}}
    assert runs[4]["text"] == {"content": "LinkedIn", "link": {"url": "https://www.linkedin.com/in/u"}}


def test_about_custom_emoji_is_idempotent_when_notion_matches(notion_stub, settings):
    gh_id = "45ce454c-d427-4f53-9489-e5d0f3d1db6b"
    about = About("About me", ("I build things.",), (Link("GitHub", url="https://github.com/u", icon=":github:"),))
    existing_links = block("p2", "paragraph", [
        {
            "type": "mention",
            "mention": {"type": "custom_emoji", "custom_emoji": {"id": gh_id, "name": "github", "url": "https://img"}},
            "plain_text": ":github:",
        },
        rich(" "),
        rich("GitHub", link="https://github.com/u", bold=True),
    ])
    blocks = [
        block("h1", "heading_2", [rich("About me")]),
        block("p1", "paragraph", [rich("I build things.")]),
        existing_links,
        block("db", "child_database", title="My projects"),
    ]
    notion_stub.on("GET", r"custom_emojis", list_response([{"id": gh_id, "name": "github", "url": "https://img"}]))
    notion_stub.on("GET", rf"blocks/{HOME}/children", list_response(blocks))

    report = run_sync(settings, Content(about=about), ChangeSet(about=True))

    assert report.errors == []
    assert report.warnings == []
    assert report.changes[0].action == "unchanged"
    assert notion_stub.writes() == []


def test_one_failing_entity_does_not_stop_the_others(notion_stub, settings):
    entries = parse_career(career_yaml([career_entry(key="first-job"), career_entry(key="second-job")]))
    notion_stub.on("POST", rf"data_sources/{CAREER_DS}/query", list_response([]))
    notion_stub.on("POST", r"pages", api_error(400, "validation_error", "bad property"), page(ROW))

    report = run_sync(settings, Content(career={e.key: e for e in entries}), ChangeSet(career=entries))

    assert len(report.errors) == 1
    assert report.errors[0].startswith("career:first-job")
    assert len(notion_stub.find("POST", r"pages")) == 2
    assert ("career:second-job", "create") in [(c.entity, c.action) for c in report.changes]
