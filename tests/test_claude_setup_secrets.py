"""claude-setup/ (and its installer) must never carry secrets: auth is OAuth via /mcp and env vars."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SETUP = ROOT / "claude-setup"
SECRET_WORDS = ("TOKEN", "SECRET", "API_KEY", "APIKEY", "PASSWORD", "AUTH")


def _scanned_files() -> list[Path]:
    files = [p for p in sorted(SETUP.rglob("*")) if p.is_file()]
    files.append(ROOT / "scripts" / "install-claude.sh")
    return files


def test_setup_tree_exists():
    for rel in (
        "agents/notion-sync.md",
        "agents/grammar-style.md",
        "commands/sync-notion.md",
        "commands/check-grammar.md",
        "settings.json",
        "mcp.json",
    ):
        assert (SETUP / rel).is_file(), f"claude-setup/{rel} is missing"


@pytest.mark.parametrize("path", _scanned_files(), ids=lambda p: p.relative_to(ROOT).as_posix())
def test_no_secret_patterns(path, secret_scan):
    hits = secret_scan(path.read_text(encoding="utf-8"))
    assert not hits, f"{path.relative_to(ROOT)} looks like it contains a secret: {hits}"


def test_scanner_catches_planted_values(secret_scan):
    # Built at runtime so this file itself contains no secret-shaped strings.
    planted = [
        "ntn_" + "A1" * 20,
        "sk-" + "ant-" + "x" * 30,
        "NOTION_TOKEN=" + "abc123" * 3,
        '"ANTHROPIC_API_KEY": "' + "k" * 20 + '"',
    ]
    for value in planted:
        assert secret_scan(value), f"scanner missed {value[:8]}…"
    assert not secret_scan("NOTION_TOKEN: ${{ secrets.NOTION_TOKEN }}")
    assert not secret_scan('echo `NOTION_TOKEN` or set "$NOTION_TOKEN"')


def test_mcp_json_has_no_credentials():
    data = json.loads((SETUP / "mcp.json").read_text(encoding="utf-8"))
    servers = data.get("mcpServers", {})
    assert servers, "mcp.json defines no servers"
    for name, server in servers.items():
        assert "headers" not in server, f"MCP server {name!r} sets headers; use OAuth via /mcp instead"
        assert not server.get("env"), f"MCP server {name!r} passes env values"
        url = server.get("url", "")
        if url:
            assert url.startswith("https://"), f"MCP server {name!r} must use https"
            assert "@" not in url.split("//", 1)[1].split("/", 1)[0], "credentials in URL"
            assert "?" not in url, f"MCP server {name!r} URL carries query parameters"


def test_settings_env_has_no_secret_names():
    data = json.loads((SETUP / "settings.json").read_text(encoding="utf-8"))
    for key in data.get("env", {}):
        assert not any(word in key.upper() for word in SECRET_WORDS), f"settings.json env sets {key}"
    for key in ("apiKeyHelper", "awsAuthRefresh", "awsCredentialExport"):
        assert key not in data, f"settings.json must not configure {key}"


def test_settings_deny_reading_env_files():
    deny = json.loads((SETUP / "settings.json").read_text(encoding="utf-8"))["permissions"]["deny"]
    assert "Read(.env)" in deny
    assert "Read(.env.*)" in deny
