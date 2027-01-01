"""scripts/install-claude.sh never overwrites an existing, different file without an explicit yes."""
from __future__ import annotations

import os
import select
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

if sys.platform == "win32" or shutil.which("bash") is None:
    pytest.skip("the installer is a bash script", allow_module_level=True)

import pty  # noqa: E402  (POSIX only)

ROOT = Path(__file__).resolve().parents[1]
SCRIPT_REL = Path("scripts") / "install-claude.sh"
MAPPED = {
    "agents/notion-sync.md": ".claude/agents/notion-sync.md",
    "agents/grammar-style.md": ".claude/agents/grammar-style.md",
    "commands/sync-notion.md": ".claude/commands/sync-notion.md",
    "commands/check-grammar.md": ".claude/commands/check-grammar.md",
    "settings.json": ".claude/settings.json",
    "mcp.json": ".mcp.json",
}
OLD_SETTINGS = '{"my": "hand-made settings"}\n'


@pytest.fixture
def sandbox(tmp_path) -> Path:
    """A minimal repo copy: the script and claude-setup/, nothing else."""
    (tmp_path / "scripts").mkdir()
    shutil.copy2(ROOT / SCRIPT_REL, tmp_path / SCRIPT_REL)
    shutil.copytree(ROOT / "claude-setup", tmp_path / "claude-setup")
    return tmp_path


def _run(sandbox: Path, *args: str) -> subprocess.CompletedProcess:
    # start_new_session detaches the controlling terminal, so /dev/tty can't be opened.
    return subprocess.run(
        ["bash", str(sandbox / SCRIPT_REL), *args],
        cwd=sandbox,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=60,
        start_new_session=True,
    )


def _run_in_pty(sandbox: Path, answer: str, timeout: float = 60.0) -> tuple[int, str, bool]:
    """Run the installer with a real terminal and type `answer` at the first [y/N] prompt."""
    argv = ["bash", str(sandbox / SCRIPT_REL)]
    pid, fd = pty.fork()
    if pid == 0:  # child
        try:
            os.chdir(sandbox)
            os.execvp(argv[0], argv)
        finally:
            os._exit(127)

    out = bytearray()
    answered = False
    status = None
    deadline = time.monotonic() + timeout
    try:
        while True:
            if time.monotonic() > deadline:
                os.kill(pid, signal.SIGKILL)
                raise AssertionError("installer timed out:\n" + out.decode(errors="replace"))
            ready, _, _ = select.select([fd], [], [], 0.1)
            if ready:
                try:
                    chunk = os.read(fd, 4096)
                except OSError:  # EIO on Linux once the child has exited
                    chunk = b""
                if not chunk:
                    break
                out += chunk
                if not answered and b"[y/N]" in out:
                    os.write(fd, answer.encode() + b"\n")
                    answered = True
                continue
            done, st = os.waitpid(pid, os.WNOHANG)
            if done:
                status = st
                while select.select([fd], [], [], 0)[0]:
                    try:
                        chunk = os.read(fd, 4096)
                    except OSError:
                        break
                    if not chunk:
                        break
                    out += chunk
                break
    finally:
        if status is None:
            _, status = os.waitpid(pid, 0)
        os.close(fd)
    return os.waitstatus_to_exitcode(status), out.decode(errors="replace"), answered


def _created_files(sandbox: Path) -> set[str]:
    found = set()
    for path in sandbox.rglob("*"):
        rel = path.relative_to(sandbox).as_posix()
        if path.is_file() and not rel.startswith(("scripts/", "claude-setup/")):
            found.add(rel)
    return found


def test_fresh_install_adds_exactly_the_mapped_files(sandbox):
    proc = _run(sandbox)
    assert proc.returncode == 0, proc.stderr
    assert _created_files(sandbox) == set(MAPPED.values())
    for src, dest in MAPPED.items():
        assert (sandbox / dest).read_bytes() == (sandbox / "claude-setup" / src).read_bytes()


def test_second_run_changes_nothing(sandbox):
    assert _run(sandbox).returncode == 0
    proc = _run(sandbox)
    assert proc.returncode == 0, proc.stderr
    assert "0 installed" in proc.stdout
    assert proc.stdout.count("unchanged  ") == len(MAPPED)
    assert _created_files(sandbox) == set(MAPPED.values())


def test_without_a_terminal_a_differing_file_is_skipped(sandbox):
    target = sandbox / ".claude" / "settings.json"
    target.parent.mkdir(parents=True)
    target.write_text(OLD_SETTINGS)

    proc = _run(sandbox)

    assert proc.returncode == 0, proc.stderr
    assert target.read_text() == OLD_SETTINGS
    assert not target.with_name("settings.json.bak").exists()
    assert "skipped" in proc.stdout
    # Missing files are still added; only the existing one is left alone.
    assert (sandbox / ".mcp.json").is_file()


def test_dry_run_writes_nothing(sandbox):
    target = sandbox / ".claude" / "settings.json"
    target.parent.mkdir(parents=True)
    target.write_text(OLD_SETTINGS)

    proc = _run(sandbox, "--dry-run")

    assert proc.returncode == 0, proc.stderr
    assert target.read_text() == OLD_SETTINGS
    assert _created_files(sandbox) == {".claude/settings.json"}
    assert "would add" in proc.stdout


@pytest.mark.parametrize("answer", ["n", "", "maybe"])
def test_anything_but_yes_keeps_the_existing_file(sandbox, answer):
    target = sandbox / ".claude" / "settings.json"
    target.parent.mkdir(parents=True)
    target.write_text(OLD_SETTINGS)

    code, output, answered = _run_in_pty(sandbox, answer)

    assert answered, f"installer never asked before overwriting:\n{output}"
    assert code == 0, output
    assert target.read_text() == OLD_SETTINGS
    assert not target.with_name("settings.json.bak").exists()
    assert "kept" in output


def test_yes_replaces_and_keeps_a_backup(sandbox):
    target = sandbox / ".claude" / "settings.json"
    target.parent.mkdir(parents=True)
    target.write_text(OLD_SETTINGS)

    code, output, answered = _run_in_pty(sandbox, "y")

    assert answered, output
    assert code == 0, output
    assert target.read_bytes() == (sandbox / "claude-setup" / "settings.json").read_bytes()
    assert target.with_name("settings.json.bak").read_text() == OLD_SETTINGS


def test_unknown_option_fails_without_writing(sandbox):
    proc = _run(sandbox, "--force")
    assert proc.returncode == 2
    assert _created_files(sandbox) == set()
