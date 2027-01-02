"""A fake Notion HTTP API for the real notion-client, via httpx.MockTransport.

Register responses with `stub.on(METHOD, path_regex, *responses)`. The regex is
matched in full against the path after /v1/. A response is:
  - a dict             -> 200 with that JSON
  - (status, dict)     -> that status with that JSON
  - callable(call)     -> returns either of the above
Calls consume a route's responses in order and the last one repeats.
Routes registered later win over earlier ones.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

import httpx
import notion_client

API_PREFIX = "/v1/"


@dataclass
class Call:
    method: str
    path: str
    query: dict[str, str]
    body: Any
    headers: httpx.Headers


class NotionStub:
    def __init__(self) -> None:
        self.calls: list[Call] = []
        self.unmatched: list[str] = []
        self.sleeps: list[float] = []
        self._routes: list[tuple[str, re.Pattern, list]] = []

    def on(self, method: str, path: str, *responses: Any) -> "NotionStub":
        if not responses:
            raise ValueError("give at least one response")
        self._routes.append((method.upper(), re.compile(path), list(responses)))
        return self

    def handler(self, request: httpx.Request) -> httpx.Response:
        raw = request.content
        multipart = request.headers.get("content-type", "").startswith("multipart/")
        body = raw if multipart else json.loads(raw) if raw else None
        path = request.url.path
        if path.startswith(API_PREFIX):
            path = path[len(API_PREFIX):]
        call = Call(request.method, path, dict(request.url.params), body, request.headers)
        self.calls.append(call)
        for method, pattern, responses in reversed(self._routes):
            if method == request.method and pattern.fullmatch(path):
                response = responses.pop(0) if len(responses) > 1 else responses[0]
                if callable(response):
                    response = response(call)
                status, payload = response if isinstance(response, tuple) else (200, response)
                return httpx.Response(status, json=payload)
        self.unmatched.append(f"{request.method} {path}")
        return httpx.Response(
            404,
            json={
                "object": "error",
                "status": 404,
                "code": "object_not_found",
                "message": f"stub has no route for {request.method} {path}",
            },
        )

    # Inspection helpers
    def find(self, method: str, path: str) -> list[Call]:
        pattern = re.compile(path)
        return [c for c in self.calls if c.method == method.upper() and pattern.fullmatch(c.path)]

    def writes(self) -> list[Call]:
        """Every call that changes Notion (queries are POSTs but only read)."""
        return [
            c for c in self.calls
            if c.method in ("PATCH", "DELETE") or (c.method == "POST" and not c.path.endswith("/query"))
        ]


def install(monkeypatch, stub: NotionStub) -> None:
    """Make portfolio_sync.notion_api build real notion-client Clients wired to the stub."""
    from portfolio_sync import notion_api

    real_client = notion_client.Client

    def factory(*args, **kwargs):
        kwargs.setdefault("client", httpx.Client(transport=httpx.MockTransport(stub.handler)))
        return real_client(*args, **kwargs)

    monkeypatch.setattr(notion_api, "Client", factory)
    monkeypatch.setattr(notion_api.time, "sleep", stub.sleeps.append)


# ---------------------------------------------------------------- response shapes
def api_error(status: int, code: str = "rate_limited", message: str = "stubbed error") -> tuple[int, dict]:
    return status, {"object": "error", "status": status, "code": code, "message": message}


def list_response(results: list[dict], next_cursor: str | None = None) -> dict:
    return {
        "object": "list",
        "results": results,
        "has_more": next_cursor is not None,
        "next_cursor": next_cursor,
    }


def rich(text: str, link: str | None = None, bold: bool = False) -> dict:
    return {
        "type": "text",
        "text": {"content": text, "link": {"url": link} if link else None},
        "annotations": {
            "bold": bold, "italic": False, "strikethrough": False,
            "underline": False, "code": False, "color": "default",
        },
        "plain_text": text,
        "href": link,
    }


def mention(page_id: str, plain_text: str = "Linked page", *, color: str = "default") -> dict:
    return {
        "type": "mention",
        "mention": {"type": "page", "page": {"id": page_id}},
        "annotations": {"bold": False, "color": color},
        "plain_text": plain_text,
        "href": f"https://www.notion.so/{page_id}",
    }


def block(block_id: str, block_type: str, runs: list[dict] | None = None, **extra: Any) -> dict:
    payload = extra if extra else {"rich_text": runs or []}
    return {"object": "block", "id": block_id, "type": block_type, block_type: payload}


def response_properties(request_props: dict) -> dict:
    """Turn request-shaped properties (as mapping.py builds them) into response shape."""
    out = {}
    for name, value in request_props.items():
        ((kind, inner),) = value.items()
        if kind in ("title", "rich_text"):
            inner = [dict(run, plain_text=run["text"]["content"]) for run in inner]
        out[name] = {"id": name[:4], "type": kind, kind: inner}
    return out


def page(page_id: str, properties: dict | None = None, icon: str | None = None) -> dict:
    return {
        "object": "page",
        "id": page_id,
        "archived": False,
        "in_trash": False,
        "icon": {"type": "emoji", "emoji": icon} if icon else None,
        "properties": properties or {},
    }


def titled_page(page_id: str, title: str, icon: str | None = None) -> dict:
    return page(page_id, {"title": {"id": "title", "type": "title", "title": [rich(title)]}}, icon)


def data_source(
    data_source_id: str,
    title: str,
    *,
    database_id: str | None = None,
    icon: str | None = None,
) -> dict:
    return {
        "object": "data_source",
        "id": data_source_id,
        "title": [rich(title)] if title else [],
        "icon": {"type": "emoji", "emoji": icon} if icon else None,
        "parent": {"type": "database_id", "database_id": database_id} if database_id else {},
    }


def database(database_id: str, title: str, icon: str | None = None) -> dict:
    return {
        "object": "database",
        "id": database_id,
        "title": [rich(title)] if title else [],
        "icon": {"type": "emoji", "emoji": icon} if icon else None,
    }
