"""The portfolio-sync CLI, run through cli.main() in a temporary git repo."""
from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from notion_stub import api_error, list_response, page
from portfolio_sync import cli, gitops, state
from samples import (
    ABOUT_MD, CAREER_DS, CONFIG_YAML, HOME, PROJECT_PATH, career_entry, career_yaml, project_md,
)

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")


def git(repo, *args) -> str:
    return subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, text=True, encoding="utf-8"
    ).stdout.strip()


def commit(repo, message: str) -> str:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD")


def write(repo, rel: str, text: str) -> None:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "portfolio"
    root.mkdir()
    write(root, "config/notion.yaml", CONFIG_YAML)
    write(root, "content/about.md", ABOUT_MD)
    write(root, PROJECT_PATH, project_md())
    write(root, "content/career.yaml", career_yaml([career_entry()]))
    git(root, "init", "-q")
    git(root, "config", "user.email", "test@example.com")
    git(root, "config", "user.name", "Test")
    git(root, "config", "commit.gpgsign", "false")
    git(root, "config", "tag.gpgsign", "false")
    commit(root, "initial content")
    return root


@pytest.fixture
def run(capsys):
    def _run(repo, *args):
        code = cli.main(["--repo", str(repo), *args])
        out, err = capsys.readouterr()
        return code, out, err
    return _run


def add_career_entry(repo) -> str:
    write(repo, "content/career.yaml", career_yaml([
        career_entry(),
        career_entry(key="new-job", name="Engineer", period="2024 – Present", current=True,
                     dates={"start": "2024-01-01"}),
    ]))
    return commit(repo, "add new job")


# ------------------------------------------------------------------ validate
def test_validate_ok(repo, run):
    code, out, _ = run(repo, "validate")
    assert code == 0
    assert "about=yes" in out
    assert "1 project(s)" in out


def test_validate_reports_disallowed_value(repo, run):
    write(repo, PROJECT_PATH, project_md(language="Go"))
    code, _, err = run(repo, "validate")
    assert code == 1
    assert "'Go' is not an allowed language" in err


def test_missing_config_is_a_config_error(repo, run):
    (repo / "config/notion.yaml").unlink()
    code, _, err = run(repo, "validate")
    assert code == 2
    assert "config file not found" in err


# -------------------------------------------------------------- target errors
def test_no_target_given(repo, run):
    code, _, err = run(repo, "plan")
    assert code == 2
    assert "choose a target" in err


def test_target_from_environment(repo, run, monkeypatch):
    monkeypatch.setenv("NOTION_SYNC_TARGET", "staging")
    code, out, _ = run(repo, "plan")
    assert code == 0
    assert "Notion sync: staging (dry run)" in out


def test_unknown_target(repo, run):
    code, _, err = run(repo, "plan", "--target", "prod")
    assert code == 2
    assert "unknown target 'prod'" in err


def test_target_with_empty_ids(repo, run):
    write(repo, "config/notion.yaml", CONFIG_YAML.replace(f"home_page: {HOME}", 'home_page: ""'))
    code, _, err = run(repo, "plan", "--target", "staging")
    assert code == 2
    assert "has no home_page" in err


def test_plan_refuses_invalid_content(repo, run):
    write(repo, PROJECT_PATH, project_md(status="Paused"))
    code, _, err = run(repo, "plan", "--target", "staging")
    assert code == 1
    assert "nothing was sent to Notion" in err


# ------------------------------------------------------- plan without a token
def test_plan_without_marker_is_full_reconcile(repo, run):
    code, out, _ = run(repo, "plan", "--target", "staging")
    assert code == 0
    assert "full reconcile" in out
    assert "No marker found for 'staging'" in out
    assert "`project:movie-idea-generator` | create or update" in out
    assert "`career:acme-intern-2022` | create or update" in out
    assert "NOTION_TOKEN is not set" in out


def test_plan_since_tag_lists_only_changed_entities(repo, run):
    git(repo, "tag", "notion/staging")
    add_career_entry(repo)

    code, out, _ = run(repo, "plan", "--target", "staging")

    assert code == 0
    assert "(tag notion/staging)" in out
    assert "`career:new-job`" in out
    assert "project:movie-idea-generator" not in out
    assert "career:acme-intern-2022" not in out


def test_plan_falls_back_to_state_file(repo, run):
    first = git(repo, "rev-parse", "HEAD")
    state.record_sync(repo / ".notion-sync/state.json", "staging", first, full=True)
    add_career_entry(repo)

    code, out, _ = run(repo, "plan", "--target", "staging")

    assert code == 0
    assert "(state file)" in out
    assert "`career:new-job`" in out


def test_plan_when_target_already_includes_head(repo, run):
    git(repo, "tag", "notion/staging")
    code, out, _ = run(repo, "plan", "--target", "staging")
    assert code == 0
    assert "already includes" in out


def test_unknown_since_ref(repo, run):
    code, _, err = run(repo, "plan", "--target", "staging", "--since", "no-such-ref")
    assert code == 2
    assert "is not a known commit" in err


def test_summary_is_appended(repo, run, tmp_path):
    summary = tmp_path / "summary.md"
    run(repo, "plan", "--target", "staging", "--summary", str(summary))
    run(repo, "plan", "--target", "staging", "--summary", str(summary))
    assert summary.read_text(encoding="utf-8").count("## Notion sync: staging (dry run)") == 2


# ---------------------------------------------------------- sync preconditions
def test_sync_refuses_uncommitted_content(repo, run, monkeypatch):
    monkeypatch.setenv("NOTION_TOKEN", "secret_test")
    write(repo, PROJECT_PATH, project_md(summary="Changed but not committed."))

    code, _, err = run(repo, "sync", "--target", "staging")

    assert code == 2
    assert "uncommitted changes" in err
    assert PROJECT_PATH in err


def test_plan_allows_uncommitted_content(repo, run):
    write(repo, PROJECT_PATH, project_md(summary="Changed but not committed."))
    code, _, _ = run(repo, "plan", "--target", "staging")
    assert code == 0


def test_sync_without_token(repo, run):
    code, _, err = run(repo, "sync", "--target", "staging")
    assert code == 2
    assert "NOTION_TOKEN is not set" in err


# ------------------------------------------------------- sync against the stub
def test_dry_run_with_token_reads_but_never_writes(repo, run, monkeypatch, notion_stub):
    first = git(repo, "rev-parse", "HEAD")
    add_career_entry(repo)
    monkeypatch.setenv("NOTION_TOKEN", "secret_test")
    notion_stub.on("POST", rf"data_sources/{CAREER_DS}/query", list_response([]))

    code, out, _ = run(repo, "plan", "--target", "staging", "--since", first, "--skip-writeups")

    assert code == 0
    assert "`career:new-job` | create" in out
    assert notion_stub.writes() == []
    assert gitops.resolve(repo, "notion/staging") is None


def test_sync_writes_changes_and_moves_markers(repo, run, monkeypatch, notion_stub):
    first = git(repo, "rev-parse", "HEAD")
    head = add_career_entry(repo)
    monkeypatch.setenv("NOTION_TOKEN", "secret_test")
    notion_stub.on("POST", rf"data_sources/{CAREER_DS}/query", list_response([]))
    notion_stub.on("POST", r"pages", page("9" * 32))

    code, out, err = run(
        repo, "sync", "--target", "staging", "--since", first, "--update-tag", "--skip-writeups"
    )

    assert code == 0, out + err
    (create,) = notion_stub.find("POST", r"pages")
    assert create.body["parent"] == {"type": "data_source_id", "data_source_id": CAREER_DS}
    assert create.body["properties"]["Key"]["rich_text"][0]["text"]["content"] == "new-job"
    assert gitops.resolve(repo, "notion/staging") == head
    saved = json.loads((repo / ".notion-sync/state.json").read_text(encoding="utf-8"))
    assert saved["targets"]["staging"]["commit"] == head
    assert "Marker notion/staging" in out


def test_failed_sync_keeps_markers(repo, run, monkeypatch, notion_stub):
    first = git(repo, "rev-parse", "HEAD")
    add_career_entry(repo)
    monkeypatch.setenv("NOTION_TOKEN", "secret_test")
    notion_stub.on("POST", rf"data_sources/{CAREER_DS}/query", list_response([]))
    notion_stub.on("POST", r"pages", api_error(400, "validation_error", "Key is not a property"))

    code, out, _ = run(
        repo, "sync", "--target", "staging", "--since", first, "--update-tag", "--skip-writeups"
    )

    assert code == 1
    assert "### Errors" in out
    assert "career:new-job" in out
    assert gitops.resolve(repo, "notion/staging") is None
    assert not (repo / ".notion-sync/state.json").exists()


# -------------------------------------------------------------------- status
def test_status_before_and_after_tagging(repo, run):
    code, out, _ = run(repo, "status")
    assert code == 0
    assert "staging: tag notion/staging=none" in out
    assert "production: tag notion/production=none" in out
    assert "behind HEAD (or never synced)" in out

    git(repo, "tag", "notion/staging")
    _, out, _ = run(repo, "status", "--target", "staging")
    assert "up to date" in out
    assert "production" not in out


# --------------------------------------------------------------------- state
def test_state_round_trip_and_corrupt_file(tmp_path):
    path = tmp_path / ".notion-sync/state.json"
    assert state.get_commit(path, "staging") is None

    state.record_sync(path, "staging", "abc123", full=False)
    assert state.get_commit(path, "staging") == "abc123"
    assert json.loads(path.read_text())["targets"]["staging"]["mode"] == "incremental"

    path.write_text("{not json", encoding="utf-8")
    assert state.get_commit(path, "staging") is None
