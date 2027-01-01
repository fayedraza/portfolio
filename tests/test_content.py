"""Parsing and validation of content/ (portfolio_sync.content)."""
from __future__ import annotations

import pytest

from portfolio_sync.config import Target
from portfolio_sync.content import (
    ContentError, load_content, parse_about, parse_career, parse_project, validate,
)
from portfolio_sync.mapping import about_blocks
from samples import (
    ALLOWED, PROJECT_PATH, career_entry, career_yaml, make_content, make_project, project_md,
)


# ------------------------------------------------------------------ projects
def test_parse_project_reads_frontmatter_and_body():
    p = make_project()
    assert p.key == "movie-idea-generator"
    assert (p.start, p.end) == ("2026-01-01", "2026-02-01")
    assert p.topics == ("AI agents",)
    assert p.icon == "🎬"
    assert p.manage_subpages is False
    assert p.body.startswith("## What Is It?")
    assert p.source == PROJECT_PATH


def test_single_topic_string_becomes_tuple():
    assert make_project(topics="Web").topics == ("Web",)


def test_end_date_is_optional():
    p = make_project(dates={"start": "2026-01-01"})
    assert p.end is None


def test_unquoted_dates_are_normalised():
    # content.py accepts YAML date objects; templates/README.md says they fail. See findings.
    text = project_md().replace("'2026-01-01'", "2026-01-01")
    assert "start: 2026-01-01" in text
    assert parse_project(text, PROJECT_PATH).start == "2026-01-01"


@pytest.mark.parametrize(
    "text, message",
    [
        ("no frontmatter here", "missing YAML frontmatter"),
        ("---\nkey: [unclosed\n---\nbody", "invalid frontmatter"),
        ("---\n- a list\n---\nbody", "must be a mapping"),
    ],
)
def test_malformed_frontmatter(text, message):
    with pytest.raises(ContentError, match=message):
        parse_project(text, PROJECT_PATH)


@pytest.mark.parametrize("key", ["Movie-Idea", "movie_idea", "movie--idea", "-movie"])
def test_bad_keys_are_rejected(key):
    with pytest.raises(ContentError, match="lowercase words"):
        parse_project(project_md(key=key), PROJECT_PATH)


@pytest.mark.parametrize("field", ["key", "name", "summary", "status", "language", "github"])
def test_required_fields(field):
    with pytest.raises(ContentError, match=f"'{field}' is required"):
        parse_project(project_md(**{field: None}), PROJECT_PATH)


def test_missing_start_date():
    with pytest.raises(ContentError, match="dates.start"):
        parse_project(project_md(dates={"end": "2026-02-01"}), PROJECT_PATH)


def test_invalid_date_string():
    with pytest.raises(ContentError, match="must be a date"):
        parse_project(project_md(dates={"start": "2026-13-01"}), PROJECT_PATH)


def test_manage_subpages_must_be_boolean():
    with pytest.raises(ContentError, match="true or false"):
        parse_project(project_md(manage_subpages="yes"), PROJECT_PATH)


# --------------------------------------------------------------------- about
def test_about_bullets_become_list_items():
    about = parse_about("---\nheading: Hi\n---\nIntro - with\na dash.\n\n- One\n  goes on.\n- **Two**.\n")
    assert about.paragraphs == ("Intro - with a dash.", "- One goes on.", "- **Two**.")
    blocks = about_blocks(about, Target("staging", "h", "p", "g", "c"))
    assert [(kind, "".join(run["text"]["content"] for run in runs)) for kind, runs in blocks] == [
        ("heading_2", "Hi"), ("paragraph", "Intro - with a dash."),
        ("bulleted_list_item", "One goes on."), ("bulleted_list_item", "Two."),
    ]


def test_parse_about_paragraphs_and_links():
    from samples import ABOUT_MD

    about = parse_about(ABOUT_MD)
    assert about.heading == "About Me"
    assert about.paragraphs == ("I build things with Python.", "I study things.")
    assert [(link.label, link.url, link.notion_page, link.icon) for link in about.links] == [
        ("GitHub", "https://github.com/u", None, None),
        ("Projects", None, "projects", None),
    ]


def test_about_link_icon_renders_before_url():
    about = parse_about(
        "---\nheading: About Me\nlinks:\n"
        "  - { label: GitHub, icon: '🐙', url: 'https://github.com/u' }\n"
        "  - { label: Projects, notion_page: projects }\n"
        "---\nHello.\n"
    )
    assert about.links[0].icon == "🐙"
    assert about.links[1].icon is None
    blocks = about_blocks(about, Target("staging", "h", "p", "g", "c"))
    _, runs = blocks[-1]
    assert [
        (r.get("type"), (r.get("text") or {}).get("content"), ((r.get("text") or {}).get("link") or {}).get("url"))
        for r in runs
    ] == [
        ("text", "🐙 ", None),
        ("text", "GitHub", "https://github.com/u"),
        ("text", " · ", None),
        ("mention", None, None),
    ]
    assert runs[-1]["annotations"] == {"color": "gray"}


def test_about_link_custom_emoji_renders_mention_or_omits_when_missing():
    from portfolio_sync.richtext import signature

    about = parse_about(
        "---\nheading: About Me\nlinks:\n"
        "  - { label: GitHub, icon: ':github:', url: 'https://github.com/u' }\n"
        "  - { label: LinkedIn, icon: ':linkedin:', url: 'https://www.linkedin.com/in/u' }\n"
        "---\nHello.\n"
    )
    emoji_id = "45ce454c-d427-4f53-9489-e5d0f3d1db6b"
    blocks = about_blocks(
        about, Target("staging", "h", "p", "g", "c"), custom_emojis={"github": emoji_id}
    )
    _, runs = blocks[-1]
    assert runs[0] == {
        "type": "mention",
        "mention": {"type": "custom_emoji", "custom_emoji": {"id": emoji_id}},
    }
    assert runs[1]["text"]["content"] == " "
    assert runs[2]["text"] == {"content": "GitHub", "link": {"url": "https://github.com/u"}}
    assert runs[2]["annotations"] == {"bold": True}
    # Missing :linkedin: is omitted rather than rendered as literal ":linkedin:"
    assert runs[3]["text"]["content"] == " · "
    assert runs[4]["text"] == {"content": "LinkedIn", "link": {"url": "https://www.linkedin.com/in/u"}}
    assert runs[4]["annotations"] == {"bold": True}

    # Signature matches Notion's read-back shape (which adds name, url, plain_text)
    readback = [
        {
            "type": "mention",
            "mention": {"type": "custom_emoji", "custom_emoji": {"id": emoji_id, "name": "github", "url": "https://x"}},
            "plain_text": ":github:",
        },
        {"type": "text", "text": {"content": " ", "link": None}, "plain_text": " "},
        {"type": "text", "text": {"content": "GitHub", "link": {"url": "https://github.com/u"}}, "annotations": {"bold": True}},
        {"type": "text", "text": {"content": " · ", "link": None}},
        {"type": "text", "text": {"content": "LinkedIn", "link": {"url": "https://www.linkedin.com/in/u"}}, "annotations": {"bold": True}},
    ]
    assert signature(runs) == signature(readback)


@pytest.mark.parametrize(
    "link, message",
    [
        ('{ label: X, url: "https://x.dev", notion_page: projects }', "exactly one of"),
        ("{ label: X }", "exactly one of"),
        ("{ url: \"https://x.dev\" }", "needs a label"),
        ("{ label: X, notion_page: nowhere }", "notion_page must be one of"),
    ],
)
def test_about_link_errors(link, message):
    text = f"---\nheading: About me\nlinks:\n  - {link}\n---\nHello.\n"
    with pytest.raises(ContentError, match=message):
        parse_about(text)


# -------------------------------------------------------------------- career
def test_parse_career_list_form():
    (entry,) = parse_career(career_yaml([career_entry(highlights=None)]))
    assert entry.key == "acme-intern-2022"
    assert (entry.start, entry.end) == ("2022-06-01", "2022-08-31")
    assert entry.highlights == ""
    assert entry.current is False


def test_parse_career_entries_mapping_form():
    text = "entries:\n" + "\n".join("  " + line for line in career_yaml([career_entry()]).splitlines())
    assert [e.key for e in parse_career(text)] == ["acme-intern-2022"]


def test_career_entry_must_be_mapping():
    with pytest.raises(ContentError, match="entry 1: must be a mapping"):
        parse_career("- just a string\n")


def test_career_current_must_be_boolean():
    with pytest.raises(ContentError, match="'current' must be true or false"):
        parse_career(career_yaml([career_entry(current="no")]))


# -------------------------------------------------------------- load_content
def _write(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_load_content_ignores_underscore_files(tmp_path):
    _write(tmp_path, PROJECT_PATH, project_md())
    _write(tmp_path, "content/projects/_draft.md", "not even frontmatter")

    content, errors = load_content(tmp_path)

    assert errors == []
    assert list(content.projects) == ["movie-idea-generator"]


def test_load_content_reports_duplicate_project_keys(tmp_path):
    _write(tmp_path, PROJECT_PATH, project_md())
    _write(tmp_path, "content/projects/copy.md", project_md())

    content, errors = load_content(tmp_path)

    assert len(content.projects) == 1
    assert any("also used by" in e for e in errors)


def test_load_content_reports_duplicate_career_keys(tmp_path):
    _write(tmp_path, "content/career.yaml", career_yaml([career_entry(), career_entry()]))

    _, errors = load_content(tmp_path)

    assert errors == ["content/career.yaml: duplicate key 'acme-intern-2022'"]


def test_load_content_collects_every_error(tmp_path):
    _write(tmp_path, "content/projects/a.md", "no frontmatter")
    _write(tmp_path, "content/projects/b.md", project_md(key="b", summary=None))
    _write(tmp_path, "content/about.md", "no frontmatter")

    _, errors = load_content(tmp_path)

    assert len(errors) == 3


# ------------------------------------------------------------------ validate
def test_valid_content_has_no_errors():
    content = make_content([(PROJECT_PATH, project_md())], career=career_yaml([career_entry()]))
    assert validate(content, ALLOWED) == []


@pytest.mark.parametrize(
    "changes, expected",
    [
        ({"status": "Paused"}, "'Paused' is not an allowed status"),
        ({"language": "Go"}, "'Go' is not an allowed language"),
        ({"topics": ["AI agents", "Robots"]}, "'Robots' is not an allowed topic"),
        ({"dates": {"start": "2026-02-01", "end": "2026-01-01"}}, "dates.end is before dates.start"),
        ({"github": "http://github.com/u/x"}, "github must be an https:// URL"),
        ({"front_image": "http://example.com/x.png"}, "front_image must be an https:// URL"),
    ],
)
def test_project_validation_errors(changes, expected):
    content = make_content([(PROJECT_PATH, project_md(**changes))])
    errors = validate(content, ALLOWED)
    assert len(errors) == 1
    assert expected in errors[0]
    assert errors[0].startswith(PROJECT_PATH)


def test_disallowed_value_message_points_to_config():
    content = make_content([(PROJECT_PATH, project_md(language="Go"))])
    (error,) = validate(content, ALLOWED)
    assert "config/notion.yaml" in error


@pytest.mark.parametrize(
    "changes, expected",
    [
        ({"type": "Hobby"}, "'Hobby' is not an allowed type"),
        ({"dates": {"start": "2022-06-01", "end": "2022-01-01"}}, "dates.end is before dates.start"),
    ],
)
def test_career_validation_errors(changes, expected):
    content = make_content(career=career_yaml([career_entry(**changes)]))
    (error,) = validate(content, ALLOWED)
    assert expected in error
    assert "'acme-intern-2022'" in error


def test_kind_without_allowed_list_is_not_checked():
    content = make_content([(PROJECT_PATH, project_md(language="Go"))])
    assert validate(content, {**ALLOWED, "language": []}) == []
