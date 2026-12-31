"""Sample content, config and IDs shared by the tests."""
from __future__ import annotations

import yaml

from portfolio_sync.content import Content, Project, parse_about, parse_career, parse_project

HOME = "1" * 32
PROJECTS = "2" * 32
GALLERY_DS = "3" * 32
CAREER_DS = "4" * 32
WRITEUP = "5" * 32
ROW = "6" * 32
ROW2 = "7" * 32

PROJECT_KEY = "movie-idea-generator"
PROJECT_PATH = f"content/projects/{PROJECT_KEY}.md"

PROJECT_FIELDS = {
    "key": PROJECT_KEY,
    "name": "Movie Idea Generator",
    "icon": "🎬",
    "summary": "Suggests movie ideas from a mood.",
    "status": "Current",
    "dates": {"start": "2026-01-01", "end": "2026-02-01"},
    "language": "Python",
    "topics": ["AI agents"],
    "github": "https://github.com/u/movie-idea-generator",
    "front_image": "https://raw.githubusercontent.com/u/movie-idea-generator/main/cover.png",
    "writeup_title": "Movie Idea Generator: Notes",
}

DEFAULT_BODY = "## What is it?\n\nIt suggests movies.\n"

CAREER_FIELDS = {
    "key": "acme-intern-2022",
    "name": "Software Engineer Intern",
    "organization": "Acme",
    "type": "Job",
    "period": "Jun – Aug 2022",
    "dates": {"start": "2022-06-01", "end": "2022-08-31"},
    "current": False,
    "highlights": "Built things.",
}

ALLOWED = {
    "status": ["Current", "Past"],
    "language": ["Python", "JavaScript"],
    "topic": ["AI agents", "Web"],
    "type": ["Job", "Education", "Certification", "Milestone"],
}

ABOUT_MD = """---
heading: About me
links:
  - { label: GitHub, url: "https://github.com/u" }
  - { label: Projects, notion_page: projects }
---
I build things
with Python.

I study things.
"""

CONFIG_YAML = f"""notion_api_version: "2025-09-03"
model: test-model
targets:
  staging:
    home_page: {HOME}
    projects_page: {PROJECTS}
    gallery_data_source: {GALLERY_DS}
    career_data_source: 44444444-4444-4444-4444-444444444444
  production:
    home_page: {"a" * 32}
    projects_page: {"b" * 32}
    gallery_data_source: {"c" * 32}
    career_data_source: {"d" * 32}
allowed:
  status: [Current, Past]
  language: [Python, JavaScript]
  topic: [AI agents, Web]
  type: [Job, Education, Certification, Milestone]
"""


def project_md(body: str = DEFAULT_BODY, **changes) -> str:
    """Project file text. Pass field=None to drop a field."""
    fields = {**PROJECT_FIELDS, **changes}
    fields = {k: v for k, v in fields.items() if v is not None}
    return "---\n" + yaml.safe_dump(fields, sort_keys=False, allow_unicode=True) + "---\n" + body


def career_entry(**changes) -> dict:
    entry = {**CAREER_FIELDS, **changes}
    return {k: v for k, v in entry.items() if v is not None}


def career_yaml(entries: list[dict]) -> str:
    return yaml.safe_dump(entries, sort_keys=False, allow_unicode=True)


def make_project(**changes) -> Project:
    key = changes.get("key", PROJECT_KEY)
    return parse_project(project_md(**changes), f"content/projects/{key}.md")


def make_content(projects=(), career: str | None = None, about: str | None = None) -> Content:
    """projects: iterable of (source path, file text)."""
    content = Content()
    for source, text in projects:
        project = parse_project(text, source)
        content.projects[project.key] = project
    if career is not None:
        content.career = {e.key: e for e in parse_career(career)}
    if about is not None:
        content.about = parse_about(about)
    return content
