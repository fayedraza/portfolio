"""Tests for deterministic grammar and writing-style validation (portfolio_sync.style)."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from portfolio_sync.content import Subpage, load_content, validate
from portfolio_sync.style import (
    check_bold_formatting,
    check_heading,
    check_markdown_body,
    check_oxford_comma_text,
    check_whitespace_and_punctuation,
    expected_title_case,
    validate_style,
)
from samples import ALLOWED, PROJECT_PATH, make_content, project_md

ROOT = Path(__file__).resolve().parents[1]


# ----------------------------------------------------------------- Title Case
@pytest.mark.parametrize(
    "raw, expected",
    [
        ("About me", "About Me"),
        ("What is it?", "What Is It?"),
        ("What does it do?", "What Does It Do?"),
        ("How it works?", "How It Works?"),
        ("Tech stack", "Tech Stack"),
        ("For Quick Updates: Regular chat", "For Quick Updates: Regular Chat"),
        ("3. Watch and steer", "3. Watch and Steer"),
        ("What Surprised me the Most?", "What Surprised Me the Most?"),
        ("Expected vs. actual: tokens, cost, and time", "Expected vs. Actual: Tokens, Cost, and Time"),
        ("Core Storage Format: Data Files + `_delta_log`", "Core Storage Format: Data Files + `_delta_log`"),
        ("vLLM Architecture & Sharing Mechanics", "vLLM Architecture & Sharing Mechanics"),
        ("Why BAML?", "Why BAML?"),
        ("1st: Teaching-Assistant", "1st: Teaching-Assistant"),
        ("High-Level Lakehouse Capabilities", "High-Level Lakehouse Capabilities"),
        ("How It's Built?", "How It's Built?"),
    ],
)
def test_expected_title_case(raw, expected):
    assert expected_title_case(raw) == expected


@pytest.mark.parametrize(
    "heading",
    [
        "About Me",
        "What Is It?",
        "What Does It Do?",
        "Why I Built It?",
        "How It Works?",
        "Tech Stack",
        "Expected vs. Actual: Tokens, Cost, and Time",
        "Core Storage Format: Data Files + `_delta_log`",
        "vLLM Architecture & Sharing Mechanics",
        "1st: Teaching-Assistant",
    ],
)
def test_valid_headings_pass(heading):
    assert check_heading(heading, "content/projects/demo.md") == []


def test_sentence_case_heading_is_rejected():
    issues = check_heading("Tech stack", "content/projects/demo.md", 10)
    assert len(issues) == 1
    assert issues[0].rule == "title-case-heading"
    assert "'Tech Stack'" in issues[0].message


def test_table_header_title_case_enforced():
    bad_body = (
        "## Tech Stack\n\n"
        "| Part of system | Built with | What It Does |\n"
        "|---|---|---|\n"
        "| Backend | Python | Serves API |\n"
    )
    issues = check_markdown_body(bad_body, "content/projects/demo.md", is_project=False)
    header_issues = [i for i in issues if i.rule == "title-case-table-header"]
    assert len(header_issues) == 2
    assert "'Part of System'" in header_issues[0].message
    assert "'Built With'" in header_issues[1].message
    assert [i.rule for i in issues if i.rule == "question-table-header-mark"] == ["question-table-header-mark"]

    good_body = (
        "## Tech Stack\n\n"
        "|  | Part of System | Built With | Formula at the Time | What It Does? |\n"
        "|---|---|---|---|---|\n"
        "| 1 | Backend | Python | Earlier | Serves API |\n"
    )
    assert check_markdown_body(good_body, "content/projects/demo.md", is_project=False) == []


@pytest.mark.parametrize(
    "heading",
    [
        "How It Works",
        "Why I Built It",
        "What's Next",
        "Where It Stands",
        "Why Plain Cloud Object Stores Break Data Pipelines",
    ],
)
def test_question_heading_without_mark_is_rejected(heading):
    issues = check_heading(heading, "content/projects/demo.md", 5)
    assert [i.rule for i in issues] == ["question-heading-mark"]


# --------------------------------------------------------------- Oxford comma
@pytest.mark.parametrize(
    "sentence",
    [
        "It estimates tokens, cost and time for each run.",
        "People can create, replace and revoke API keys.",
        "A web app to plan, run and steer a team of AI agents.",
        "The run canvas, with finished, working and planned agents.",
        "Builds apps with Java, Python, Go, Apache Flink, Kafka and AWS.",
        "It looks for an unusual hook, twist or mix of ideas.",
    ],
)
def test_missing_oxford_comma_is_caught(sentence):
    issues = check_oxford_comma_text(sentence, "content/projects/demo.md", 1)
    assert issues, f"expected oxford-comma issue for: {sentence}"
    assert all(i.rule == "oxford-comma" for i in issues)


def test_oxford_comma_checked_on_headings_and_subpage_titles():
    body = "## Expected vs. Actual: Tokens, Cost and Time\n\nDetails.\n"
    issues = check_markdown_body(body, "content/projects/demo.md", is_project=False)
    assert any(i.rule == "oxford-comma" for i in issues)

    content = make_content([(PROJECT_PATH, project_md(manage_subpages=True))])
    project = next(iter(content.projects.values()))
    content.projects[project.key] = replace(
        project,
        subpages=(
            Subpage(
                title="Demo in Detail: Logic, BAML and Dagger",
                body="Body text.\n",
                source=f"content/projects/{project.key}/details.md",
            ),
        ),
    )
    errors = validate(content, ALLOWED)
    assert any("oxford-comma" in e for e in errors)


@pytest.mark.parametrize(
    "sentence",
    [
        "It estimates tokens, cost, and time for each run.",
        "In my free time, I build agentic AI projects and read research papers.",
        "For now, those model scores are stand-ins made from rules and random numbers.",
        "You describe a task, the agents plan it and work on it, and you approve what they do.",
        "It works out the genres, suggests a movie and a book to go with them, and writes a new concept.",
        "Reusing the same LLM layer, optional repo and custom-file context, diff review, and GitHub push.",
        "Run Gemini and Llama on the same logins, labeled as normal or suspicious, to compare accuracy.",
        "GitHub Actions opens a PR with two files, the scores and the written report, so I can review them.",
        "PagedAttention adapts paging to LLM serving, eliminating memory fragmentation and enabling prefix sharing.",
        "One agent used about 408,000 tokens and finished in 12 minutes.",
        "Replay of an agent's run, showing the steps it took, the tools it called, and its token and time usage.",
        "![Photo by [Aaron Boucicault](https://unsplash.com/@nwiths) on [Unsplash](https://unsplash.com/photos/x)](https://example.com/a.jpg)",
    ],
)
def test_valid_sentences_do_not_trigger_oxford_comma_false_positives(sentence):
    assert check_oxford_comma_text(sentence, "content/projects/demo.md", 1) == []


# ------------------------------------------------------------ Bold & spacing
def test_split_word_bolding_and_spaced_bold_are_caught():
    split_issues = check_bold_formatting("Switch to a**gentic workflow** now.", "p.md", 3)
    assert [i.rule for i in split_issues] == ["bold-formatting"]

    space_issues = check_bold_formatting("Switch to ** regular chat** now.", "p.md", 4)
    assert [i.rule for i in space_issues] == ["bold-formatting"]

    assert check_bold_formatting("Switch to **agentic workflow** and **regular chat**.", "p.md", 5) == []


def test_whitespace_and_punctuation_checks():
    assert [i.rule for i in check_whitespace_and_punctuation("Hello  world.", "p.md", 1)] == ["double-space"]
    assert [i.rule for i in check_whitespace_and_punctuation("Hello world .", "p.md", 2)] == ["punctuation-spacing"]
    assert [i.rule for i in check_whitespace_and_punctuation("Hello world.  ", "p.md", 3)] == ["trailing-whitespace"]
    assert check_whitespace_and_punctuation("Hello world.", "p.md", 4) == []


# -------------------------------------------------------- Project conventions
def test_project_footer_order_enforced():
    bad_body = (
        "## What Is It?\n\nA tool.\n\n"
        "**Code:** [github.com/u/x](https://github.com/u/x)\n\n"
        "**Last updated:** January 2027\n\n"
        "## Read More\n\nDetails here.\n"
    )
    issues = check_markdown_body(bad_body, "content/projects/x.md", is_project=True)
    assert any(i.rule == "project-footer-order" for i in issues)

    good_body = (
        "## What Is It?\n\nA tool.\n\n"
        "## Read More\n\nDetails here.\n\n"
        "**Code:** [github.com/u/x](https://github.com/u/x)\n\n"
        "**Last updated:** January 2027\n"
    )
    assert check_markdown_body(good_body, "content/projects/x.md", is_project=True) == []


def test_unsplash_attribution_format_enforced():
    bad_body = "![Photo from Unsplash](https://images.unsplash.com/photo-123)\n\n## What Is It?\n\nA tool.\n"
    issues = check_markdown_body(bad_body, "content/projects/x.md", is_project=True)
    assert [i.rule for i in issues] == ["unsplash-attribution"]

    good_body = (
        "![Photo by [Jane Doe](https://unsplash.com/@janedoe) on [Unsplash]"
        "(https://unsplash.com/photos/abc)](https://images.unsplash.com/photo-123)\n\n"
        "## What Is It?\n\nA tool.\n"
    )
    assert check_markdown_body(good_body, "content/projects/x.md", is_project=True) == []


def test_code_fences_are_ignored():
    body = "## What Is It?\n\n```markdown\n## not a heading\nfoo, bar and baz\n```\n"
    assert check_markdown_body(body, "content/projects/x.md", is_project=True) == []


def test_validate_runs_style_checks_by_default():
    content = make_content([(PROJECT_PATH, project_md(body="## Tech stack\n\nPython.\n"))])
    errors = validate(content, ALLOWED)
    assert any("title-case-heading" in e for e in errors)
    assert validate(content, ALLOWED, check_style=False) == []


def test_committed_content_passes_all_style_rules():
    content, load_errors = load_content(ROOT)
    assert load_errors == []
    assert validate_style(content) == []
