"""Shared fixtures: no secrets, no real network, and a fake Notion API behind the real notion-client."""
from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Union

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[1]

try:  # Prefer the installed package (pip install ".[dev]"); fall back to the source tree.
    import portfolio_sync  # noqa: F401
except ImportError:  # pragma: no cover - depends on how the tests are run
    sys.path.insert(0, str(ROOT / "sync"))

SENSITIVE_ENV_PREFIXES = ("NOTION_",)
SENSITIVE_ENV_NAMES = {"ANTHROPIC_API_KEY", "GITHUB_TOKEN", "GH_TOKEN"}


def make_clean_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """A copy of os.environ without Notion/Anthropic/GitHub credentials or sync settings."""
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(SENSITIVE_ENV_PREFIXES) and k not in SENSITIVE_ENV_NAMES
    }
    if extra:
        env.update(extra)
    return env


@pytest.fixture(autouse=True)
def _no_secrets_no_network(monkeypatch):
    """Every test runs without credentials and cannot reach a real server."""
    for name in list(os.environ):
        if name.startswith(SENSITIVE_ENV_PREFIXES) or name in SENSITIVE_ENV_NAMES:
            monkeypatch.delenv(name, raising=False)

    def _blocked(self, request):  # pragma: no cover - only hit by a buggy test
        raise RuntimeError(f"tests must not reach the network: {request.method} {request.url}")

    # MockTransport is a different class, so the fake Notion API still works.
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", _blocked)


@pytest.fixture
def repo_root() -> Path:
    return ROOT


@pytest.fixture
def clean_env() -> Callable[..., dict[str, str]]:
    return make_clean_env


# --- secret scanning -------------------------------------------------------

SECRET_PATTERNS: dict[str, str] = {
    "Notion integration token": r"\b(?:secret|ntn)_[A-Za-z0-9]{30,}",
    "Anthropic API key": r"\bsk-ant-[A-Za-z0-9_\-]{20,}",
    "OpenAI-style key": r"\bsk-[A-Za-z0-9]{32,}",
    "GitHub token": r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})",
    "AWS access key id": r"\bAKIA[0-9A-Z]{16}\b",
    "Slack token": r"\bxox[abprs]-[A-Za-z0-9-]{10,}",
    "Private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "Bearer token": r"(?i)\bbearer\s+[A-Za-z0-9._\-]{20,}",
    # NAME=value / NAME: value / "NAME": "value" with a literal (not $VAR / ${{ }}) value.
    "Credential assignment": (
        r"\b(?:[A-Z][A-Z0-9_]*(?:TOKEN|SECRET|API_KEY|PASSWORD))\b[\"']?\s*[:=]\s*[\"']?"
        r"[^\s\"'$<{][^\s\"']{7,}"
    ),
}


def find_secrets(text: str) -> list[str]:
    hits = []
    for label, pattern in SECRET_PATTERNS.items():
        for match in re.finditer(pattern, text):
            hits.append(f"{label}: {match.group(0)[:12]}…")
    return hits


@pytest.fixture
def secret_scan() -> Callable[[str], list[str]]:
    return find_secrets


# --- fake Notion API -------------------------------------------------------

Reply = Union[tuple[int, Any], Callable[["RecordedRequest"], tuple[int, Any]]]


@dataclass
class RecordedRequest:
    method: str
    path: str  # without the /v1/ prefix, e.g. "data_sources/abc/query"
    query: dict[str, str]
    body: Any
    headers: httpx.Headers


@dataclass
class FakeNotionAPI:
    """Routes (method, path) to queued replies. The last queued reply repeats."""

    routes: dict[tuple[str, str], list[Reply]] = field(default_factory=dict)
    requests: list[RecordedRequest] = field(default_factory=list)

    def add(self, method: str, path: str, *replies: Reply) -> None:
        self.routes.setdefault((method.upper(), path), []).extend(replies)

    def calls(self, method: str | None = None, path: str | None = None) -> list[RecordedRequest]:
        return [
            r for r in self.requests
            if (method is None or r.method == method.upper()) and (path is None or r.path == path)
        ]

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.startswith("/v1/"):
            path = path[len("/v1/"):]
        body = json.loads(request.content) if request.content else None
        recorded = RecordedRequest(
            method=request.method,
            path=path,
            query=dict(request.url.params),
            body=body,
            headers=request.headers,
        )
        self.requests.append(recorded)
        queue = self.routes.get((request.method, path))
        if not queue:
            return httpx.Response(
                404,
                json={"object": "error", "status": 404, "code": "object_not_found",
                      "message": f"fake Notion has no route for {request.method} {path}"},
            )
        reply = queue.pop(0) if len(queue) > 1 else queue[0]
        if callable(reply):
            reply = reply(recorded)
        status, payload = reply
        return httpx.Response(status, json=payload)


def notion_error(status: int, code: str, message: str = "fake error") -> tuple[int, dict]:
    return status, {"object": "error", "status": status, "code": code, "message": message}


@pytest.fixture
def fake_notion(monkeypatch) -> FakeNotionAPI:
    """Make portfolio_sync.notion_api.Notion use the real notion-client over a fake transport."""
    from notion_client import Client as RealClient

    from portfolio_sync import notion_api

    api = FakeNotionAPI()
    transport = httpx.MockTransport(api.handler)

    def client_factory(**kwargs):
        return RealClient(client=httpx.Client(transport=transport), **kwargs)

    monkeypatch.setattr(notion_api, "Client", client_factory)
    return api


@pytest.fixture
def notion_error_reply() -> Callable[..., tuple[int, dict]]:
    return notion_error


@pytest.fixture
def notion_stub(monkeypatch):
    """The real notion-client, talking to a fake Notion API over httpx.MockTransport."""
    from notion_stub import NotionStub, install

    stub = NotionStub()
    install(monkeypatch, stub)
    yield stub
    assert not stub.unmatched, f"requests with no stub route: {stub.unmatched}"
