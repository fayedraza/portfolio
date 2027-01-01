"""The committed content passes `portfolio-sync validate`, through the real CLI entry points."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from importlib import metadata
from pathlib import Path

import pytest
import yaml

from portfolio_sync import cli

ROOT = Path(__file__).resolve().parents[1]
CONTENT = ROOT / "content"
EXPECTED_PROJECTS = ["ai-agent", "authentication-service", "movie-idea-generator-agent"]


def _project_files() -> list[Path]:
    return sorted((CONTENT / "projects").glob("*.md"))


def _career_entries() -> list:
    data = yaml.safe_load((CONTENT / "career.yaml").read_text(encoding="utf-8"))
    assert isinstance(data, list), "content/career.yaml must be a YAML list"
    return data


def test_content_files_exist():
    assert (CONTENT / "about.md").is_file()
    assert (CONTENT / "career.yaml").is_file()
    names = {p.stem for p in _project_files()}
    missing = [key for key in EXPECTED_PROJECTS if key not in names]
    assert not missing, f"missing content/projects/<key>.md for: {missing}"


def test_validate_passes_via_main(capsys):
    code = cli.main(["--repo", str(ROOT), "validate"])
    out, err = capsys.readouterr()
    assert code == 0, f"portfolio-sync validate failed:\n{err}"
    assert "about=yes" in out
    assert f"{len(_project_files())} project(s)" in out
    assert f"{len(_career_entries())} career entr" in out


def test_career_keys_unique_and_well_formed():
    keys = [entry.get("key") for entry in _career_entries()]
    assert all(keys), "every career entry needs a key"
    assert len(keys) == len(set(keys)), "career keys must be unique"
    for key in keys:
        assert len(key) <= 80
        assert key == key.lower() and " " not in key


def test_validate_passes_as_a_process(clean_env):
    """Same check in a fresh interpreter, the way the CLI runs in CI (no secrets in its env)."""
    pythonpath = os.pathsep.join(filter(None, [str(ROOT / "sync"), os.environ.get("PYTHONPATH")]))
    proc = subprocess.run(
        [sys.executable, "-m", "portfolio_sync.cli", "--repo", str(ROOT), "validate"],
        cwd=ROOT,
        env=clean_env({"PYTHONPATH": pythonpath}),
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.startswith("OK:")


def test_console_script_points_at_cli_main():
    eps = [ep for ep in metadata.entry_points(group="console_scripts") if ep.name == "portfolio-sync"]
    if not eps:
        pytest.skip("package not installed; run `pip install -e '.[dev]'` to check the console script")
    assert eps[0].value == "portfolio_sync.cli:main"
    assert eps[0].load() is cli.main


# --- validate must actually reject bad content -----------------------------

def _copy_repo(tmp_path: Path) -> Path:
    dest = tmp_path / "repo"
    dest.mkdir()
    for name in ("content", "config", "schema", "templates"):
        if (ROOT / name).is_dir():
            shutil.copytree(ROOT / name, dest / name)
    return dest


def test_validate_rejects_key_not_matching_file_name(tmp_path, capsys):
    repo = _copy_repo(tmp_path)
    src = repo / "content" / "projects" / "ai-agent.md"
    src.rename(src.with_name("ai-agent-renamed.md"))
    code = cli.main(["--repo", str(repo), "validate"])
    _, err = capsys.readouterr()
    assert code == 1
    assert "Validation failed" in err


def test_validate_rejects_unknown_front_matter_field(tmp_path, capsys):
    repo = _copy_repo(tmp_path)
    path = repo / "content" / "projects" / "authentication-service.md"
    text = path.read_text(encoding="utf-8")
    assert "key: authentication-service\n" in text
    path.write_text(
        text.replace("key: authentication-service\n", "key: authentication-service\nnot_a_field: 1\n", 1),
        encoding="utf-8",
    )
    code = cli.main(["--repo", str(repo), "validate"])
    _, err = capsys.readouterr()
    assert code == 1
    assert "Validation failed" in err


def test_committed_about_uses_pdf_resume_not_github_link():
    from portfolio_sync.content import parse_about

    about = parse_about((CONTENT / "about.md").read_text(encoding="utf-8"))
    assert (CONTENT / "resume" / "Fayed_Raza_Resume.pdf").is_file()
    resume_links = [link for link in about.links if link.label.strip().casefold() == "resume"]
    assert len(resume_links) == 1
    assert resume_links[0].url == "https://fayedraza.github.io/portfolio/Fayed_Raza_Resume.pdf"
    assert resume_links[0].notion_page is None
