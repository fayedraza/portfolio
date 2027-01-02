"""The workflow skips staging cleanly when unconfigured, and promotes only behind PRODUCTION_ENABLED."""
from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "notion-sync.yml"
GATED = "steps.preflight.outputs.ready == 'true'"
STAGING_ENV = (
    "NOTION_STAGING_HOME_PAGE",
    "NOTION_STAGING_PROJECTS_PAGE",
    "NOTION_STAGING_GALLERY_DATA_SOURCE",
    "NOTION_STAGING_CAREER_DATA_SOURCE",
)


@pytest.fixture(scope="module")
def wf() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def _squash(text: str) -> str:
    return " ".join(str(text).split())


def _preflight(wf: dict) -> dict:
    steps = [s for s in wf["jobs"]["stage"]["steps"] if s.get("id") == "preflight"]
    assert len(steps) == 1, "stage needs exactly one step with id: preflight"
    return steps[0]


def _heredoc(run: str) -> list[str]:
    lines = run.splitlines()
    start = next(i for i, line in enumerate(lines) if "<<'PY'" in line)
    end = next(i for i in range(start + 1, len(lines)) if lines[i].strip() == "PY")
    return lines[start + 1:end] + [lines[end]]


# --- staging skip gate ------------------------------------------------------

def test_preflight_runs_before_any_sync(wf):
    steps = wf["jobs"]["stage"]["steps"]
    names = [s.get("id") or s.get("name", "") for s in steps]
    pre = names.index("preflight")
    for i, step in enumerate(steps):
        if "portfolio-sync sync" in step.get("run", ""):
            assert i > pre, "a sync step runs before the preflight"


def test_every_staging_write_is_gated_on_preflight(wf):
    stage = wf["jobs"]["stage"]
    pre = _preflight(wf)
    assert not pre.get("continue-on-error"), "preflight must not hide its own failures"
    gated = [s for s in stage["steps"] if "portfolio-sync sync" in s.get("run", "") or "git config" in s.get("run", "")]
    assert gated, "no sync step found in stage"
    for step in gated:
        assert _squash(step.get("if", "")) == GATED, f"step {step.get('name')!r} is not gated on the preflight"


def test_preflight_checks_token_and_staging_ids(wf):
    run = _preflight(wf)["run"]
    assert '-z "${NOTION_TOKEN:-}"' in run
    assert 'load_settings().target("staging")' in run
    assert 'echo "ready=false" >> "$GITHUB_OUTPUT"' in run
    assert 'echo "ready=true" >> "$GITHUB_OUTPUT"' in run
    assert "::notice" in run


def test_preflight_never_prints_the_token(wf):
    for line in _preflight(wf)["run"].splitlines():
        if re.search(r"\$\{?NOTION_TOKEN\b", line):
            assert "-z" in line and not line.lstrip().startswith(("echo", "printf")), line


def test_secrets_are_only_passed_through_env(wf):
    for job_name, job in wf["jobs"].items():
        for step in job.get("steps", []):
            assert "secrets." not in step.get("run", ""), f"{job_name}/{step.get('name')} uses secrets in run:"


def test_preflight_heredoc_is_valid_python(wf):
    lines = _heredoc(_preflight(wf)["run"])
    assert lines[-1] == "PY", "heredoc terminator must sit at column 0 after YAML strips the indent"
    ast.parse("\n".join(lines[:-1]))


def test_stage_exposes_staged_output(wf):
    stage = wf["jobs"]["stage"]
    assert _squash(stage["outputs"]["staged"]) == "${{ steps.preflight.outputs.ready }}"
    assert stage["environment"] == "notion-staging"


# --- production gates -------------------------------------------------------

def test_promote_requires_production_enabled_and_completed_staging(wf):
    promote = wf["jobs"]["promote"]
    condition = _squash(promote["if"])
    for part in (
        "github.event_name == 'workflow_dispatch'",
        "&& inputs.publish &&",
        "github.ref == 'refs/heads/main'",
        "vars.PRODUCTION_ENABLED == 'true'",
        "needs.stage.outputs.staged == 'true'",
    ):
        assert part in condition, f"promote.if is missing: {part}"
    assert "||" not in condition, "promote.if must be a pure conjunction of its gates"
    needs = promote["needs"]
    assert needs == "stage" or "stage" in needs


def test_publishing_is_off_unless_ticked(wf):
    # PyYAML reads the bare key `on` as True.
    publish = wf[True]["workflow_dispatch"]["inputs"]["publish"]
    assert publish["type"] == "boolean" and publish["default"] is False


def test_promote_keeps_the_production_environment(wf):
    env = wf["jobs"]["promote"]["environment"]
    name = env["name"] if isinstance(env, dict) else env
    assert name == "production"


def test_verify_prod_links_runs_after_promote_or_standalone_with_approval_env(wf):
    verify_input = wf[True]["workflow_dispatch"]["inputs"]["verify_links"]
    assert verify_input["type"] == "boolean" and verify_input["default"] is False

    job = wf["jobs"]["verify_prod_links"]
    env = job["environment"]
    assert (env["name"] if isinstance(env, dict) else env) == "production-verify"
    assert set(job["needs"]) == {"validate", "promote"}
    condition = _squash(job["if"])
    assert "needs.promote.result == 'success'" in condition
    assert "inputs.verify_links" in condition
    assert any("portfolio-sync verify-links" in s.get("run", "") for s in job["steps"])

    # Standalone verify_links run skips staging when publish is false
    stage_if = _squash(wf["jobs"]["stage"]["if"])
    assert "inputs.verify_links" in stage_if and "!inputs.publish" in stage_if


def test_stage_never_runs_on_pull_requests(wf):
    assert "github.event_name != 'pull_request'" in _squash(wf["jobs"]["stage"]["if"])


def test_least_privilege_by_default(wf):
    assert wf["permissions"] == {"contents": "read"}
    assert "permissions" not in wf["jobs"]["validate"]


def test_mass_archive_only_from_the_dispatch_input():
    for line in WORKFLOW.read_text(encoding="utf-8").splitlines():
        if "'--allow-mass-archive'" in line or '"--allow-mass-archive"' in line or " --allow-mass-archive" in line:
            assert "inputs.allow_mass_archive" in line, f"unconditional mass archive: {line.strip()}"


def test_the_required_check_runs_on_every_pull_request(wf):
    # A required check that is skipped by a path filter blocks the PR forever.
    assert "pull_request" in wf[True] and not wf[True]["pull_request"]
    assert wf["jobs"]["validate"]["name"] == "Validate content"
    assert "if" not in wf["jobs"]["validate"]


# --- what a merge syncs -----------------------------------------------------

def test_a_merge_that_changes_content_or_code_starts_a_run(wf):
    push = wf[True]["push"]
    assert push["branches"] == ["main"]
    assert set(push["paths"]) == {"content/**", "config/**", "sync/**", "pyproject.toml"}


@pytest.mark.parametrize("changed, full_input, tagged, expected", [
    ("sync/a.py", "false", True, "--full"),
    ("pyproject.toml", "false", True, "--full"),
    ("content/about.md", "false", True, ""),
    ("content/about.md", "true", True, "--full"),
    ("sync/a.py", "false", False, ""),  # with no marker, the CLI does a full reconcile itself
])
def test_code_changes_get_a_full_staging_check(wf, tmp_path, changed, full_input, tagged, expected):
    [step] = [s for s in wf["jobs"]["stage"]["steps"] if s.get("id") == "scope"]
    assert _squash(step["if"]) == GATED
    repo, output = tmp_path / "repo", tmp_path / "output"

    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                        "-c", "commit.gpgsign=false", *args], cwd=repo, check=True, capture_output=True)

    repo.mkdir()
    git("init", "-q")
    for name in ("sync/a.py", "pyproject.toml", "content/about.md"):
        (repo / name).parent.mkdir(exist_ok=True)
        (repo / name).write_text("old")
    git("add", ".")
    git("commit", "-qm", "one")
    if tagged:
        git("tag", "notion/staging")
    (repo / changed).write_text("new")
    git("commit", "-qam", "two")
    subprocess.run(["bash", "-e", "-c", step["run"]], cwd=repo, check=True,
                   env={**os.environ, "FULL_INPUT": full_input, "GITHUB_OUTPUT": str(output)})
    assert output.read_text() == f"full={expected}\n"


# --- the preflight itself, run in bash --------------------------------------

def _run_preflight(wf, tmp_path, clean_env, extra_env):
    script = tmp_path / "preflight.sh"
    script.write_text(_preflight(wf)["run"], encoding="utf-8")
    output = tmp_path / "github_output"
    summary = tmp_path / "step_summary"
    output.touch()
    summary.touch()
    bindir = tmp_path / "bin"
    bindir.mkdir()
    shim = bindir / "python"
    shim.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    shim.chmod(0o755)
    pythonpath = os.pathsep.join(filter(None, [str(ROOT / "sync"), os.environ.get("PYTHONPATH")]))
    env = clean_env({
        "PATH": f"{bindir}{os.pathsep}{os.environ.get('PATH', '')}",
        "PYTHONPATH": pythonpath,
        "GITHUB_OUTPUT": str(output),
        "GITHUB_STEP_SUMMARY": str(summary),
    })
    env.update(extra_env)
    proc = subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", str(script)],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=120,
    )
    return proc, output.read_text(), summary.read_text()


needs_bash = pytest.mark.skipif(sys.platform == "win32", reason="the preflight is a bash script")


@needs_bash
def test_preflight_skips_without_token(wf, tmp_path, clean_env):
    proc, output, summary = _run_preflight(wf, tmp_path, clean_env, {})
    assert proc.returncode == 0, proc.stderr
    assert "ready=false" in output
    assert "NOTION_TOKEN is not set" in summary


@needs_bash
def test_preflight_skips_with_bad_staging_ids(wf, tmp_path, clean_env):
    bad = {name: "not-a-notion-id" for name in STAGING_ENV}
    proc, output, summary = _run_preflight(wf, tmp_path, clean_env, {"NOTION_TOKEN": "dummy-not-a-real-token", **bad})
    assert proc.returncode == 0, proc.stderr
    assert "ready=false" in output
    assert "Staging IDs:" in summary
    assert "dummy-not-a-real-token" not in summary + proc.stdout + proc.stderr


@needs_bash
def test_preflight_ready_with_token_and_valid_ids(wf, tmp_path, clean_env):
    good = {name: uuid.uuid4().hex for name in STAGING_ENV}
    proc, output, summary = _run_preflight(wf, tmp_path, clean_env, {"NOTION_TOKEN": "dummy-not-a-real-token", **good})
    assert proc.returncode == 0, proc.stderr
    assert "ready=true" in output, (
        "preflight rejected four valid 32-hex staging IDs; if Settings.target('staging') needs more "
        f"fields, add them here. Summary:\n{summary}"
    )


def test_loader_rejects_invalid_staging_ids(monkeypatch):
    from portfolio_sync.config import ConfigError, load_settings

    for name in STAGING_ENV:
        monkeypatch.setenv(name, "not-a-notion-id")
    with pytest.raises(ConfigError):
        load_settings(ROOT).target("staging")
