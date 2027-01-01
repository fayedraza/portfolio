"""schema/content.schema.json against the templates and common mistakes."""
from __future__ import annotations

import copy
import datetime
import json
from pathlib import Path

import pytest
import yaml

jsonschema = pytest.importorskip("jsonschema")

from portfolio_sync.content import split_frontmatter  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "schema/content.schema.json").read_text(encoding="utf-8"))


def errors_for(defname: str, instance) -> list[str]:
    validator = jsonschema.Draft202012Validator({**SCHEMA, "$ref": f"#/$defs/{defname}"})
    return [e.message for e in validator.iter_errors(instance)]


def frontmatter(rel: str) -> dict:
    meta, _ = split_frontmatter((ROOT / rel).read_text(encoding="utf-8"), rel)
    return meta


def test_schema_itself_is_valid():
    jsonschema.Draft202012Validator.check_schema(SCHEMA)


def test_project_template_is_valid():
    assert errors_for("project", frontmatter("templates/project.md")) == []


def test_research_template_is_valid():
    assert errors_for("researchPaper", frontmatter("templates/research.md")) == []


def test_about_template_is_valid():
    assert errors_for("about", frontmatter("templates/about.md")) == []


def test_content_about_is_valid():
    assert errors_for("about", frontmatter("content/about.md")) == []


def test_career_template_is_valid():
    data = yaml.safe_load((ROOT / "templates/career.yaml").read_text(encoding="utf-8"))
    assert errors_for("career", data) == []


def test_unknown_field_is_rejected():
    meta = frontmatter("templates/project.md")
    meta["sumary"] = "typo"
    assert errors_for("project", meta)


def test_unquoted_date_is_rejected():
    meta = copy.deepcopy(frontmatter("templates/project.md"))
    meta["dates"]["start"] = datetime.date(2026, 1, 1)
    assert errors_for("project", meta)


def test_link_with_both_url_and_page_is_rejected():
    meta = frontmatter("templates/about.md")
    meta["links"] = [{"label": "X", "url": "https://x.dev", "notion_page": "projects"}]
    assert errors_for("about", meta)


def test_select_value_with_comma_is_rejected():
    meta = frontmatter("templates/project.md")
    meta["topics"] = ["AI, agents"]
    assert errors_for("project", meta)
