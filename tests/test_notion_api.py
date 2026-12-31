"""portfolio_sync.notion_api against the real notion-client and a stubbed HTTP layer."""
from __future__ import annotations

import itertools

import pytest
from notion_client.errors import HTTPResponseError

from notion_stub import api_error, list_response
from portfolio_sync.notion_api import Notion

TOKEN = "secret_test_token"
VERSION = "2025-09-03"


def make_notion(max_retries: int = 2) -> Notion:
    return Notion(TOKEN, VERSION, max_retries=max_retries)


def test_sends_bearer_token_and_configured_notion_version(notion_stub):
    notion_stub.on("GET", r"pages/abc", {"object": "page", "id": "abc"})

    assert make_notion().retrieve_page("abc")["id"] == "abc"

    (call,) = notion_stub.calls
    assert call.headers["authorization"] == f"Bearer {TOKEN}"
    assert call.headers["notion-version"] == VERSION


def test_children_follows_cursor_with_query_params(notion_stub):
    notion_stub.on(
        "GET", r"blocks/b1/children",
        list_response([{"id": "1"}], next_cursor="c2"),
        list_response([{"id": "2"}]),
    )

    assert [b["id"] for b in make_notion().children("b1")] == ["1", "2"]

    first, second = notion_stub.calls
    assert first.query == {"page_size": "100"}
    assert second.query == {"page_size": "100", "start_cursor": "c2"}
    assert first.body is None


def test_query_data_source_paginates_with_post_body(notion_stub):
    notion_stub.on(
        "POST", r"data_sources/ds1/query",
        list_response([{"id": "r1"}], next_cursor="next"),
        list_response([{"id": "r2"}]),
    )

    rows = make_notion().query_data_source("ds1")

    assert [r["id"] for r in rows] == ["r1", "r2"]
    first, second = notion_stub.calls
    assert first.body == {"page_size": 100}
    assert second.body == {"page_size": 100, "start_cursor": "next"}


def test_retries_rate_limit_then_succeeds(notion_stub):
    notion_stub.on("GET", r"pages/abc", api_error(429), {"object": "page", "id": "abc"})

    assert make_notion().retrieve_page("abc")["id"] == "abc"

    assert len(notion_stub.calls) == 2
    assert notion_stub.sleeps == [1]


def test_retries_5xx_with_and_without_notion_error_body(notion_stub):
    notion_stub.on(
        "GET", r"pages/abc",
        api_error(503, "service_unavailable"),
        (502, {"message": "bad gateway"}),
        {"object": "page", "id": "abc"},
    )

    make_notion(max_retries=5).retrieve_page("abc")

    assert len(notion_stub.calls) == 3
    assert notion_stub.sleeps == [1, 2]


def test_gives_up_after_max_retries(notion_stub):
    notion_stub.on("GET", r"pages/abc", api_error(500, "internal_server_error"))

    with pytest.raises(HTTPResponseError) as info:
        make_notion(max_retries=2).retrieve_page("abc")

    assert info.value.status == 500
    assert len(notion_stub.calls) == 3
    assert notion_stub.sleeps == [1, 2]


def test_does_not_retry_client_errors(notion_stub):
    notion_stub.on("PATCH", r"pages/abc", api_error(400, "validation_error", "Key is not a property"))

    with pytest.raises(HTTPResponseError) as info:
        make_notion().archive_page("abc")

    assert info.value.status == 400
    assert len(notion_stub.calls) == 1
    assert notion_stub.sleeps == []


def test_append_children_chunks_by_100_and_chains_after(notion_stub):
    counter = itertools.count()

    def respond(call):
        return list_response([{"id": f"new{next(counter)}"} for _ in call.body["children"]])

    notion_stub.on("PATCH", r"blocks/p1/children", respond)
    blocks = [
        {"object": "block", "type": "paragraph",
         "paragraph": {"rich_text": [{"type": "text", "text": {"content": str(i)}}]}}
        for i in range(250)
    ]

    created = make_notion().append_children("p1", blocks, after="h1")

    assert len(created) == 250
    assert [len(c.body["children"]) for c in notion_stub.calls] == [100, 100, 50]
    assert [c.body["after"] for c in notion_stub.calls] == ["h1", "new99", "new199"]


def test_append_children_without_after_sends_no_after(notion_stub):
    notion_stub.on("PATCH", r"blocks/p1/children", list_response([{"id": "x"}]))

    make_notion().append_children("p1", [{"object": "block", "type": "divider", "divider": {}}])

    assert "after" not in notion_stub.calls[0].body


def test_create_row_uses_data_source_parent(notion_stub):
    notion_stub.on("POST", r"pages", {"object": "page", "id": "row"})
    props = {"Name": {"title": [{"type": "text", "text": {"content": "X"}}]}}
    children = [{"object": "block", "type": "divider", "divider": {}}]

    make_notion().create_row("ds1", props, icon={"type": "emoji", "emoji": "🎬"}, children=children)

    body = notion_stub.calls[0].body
    assert body["parent"] == {"type": "data_source_id", "data_source_id": "ds1"}
    assert body["properties"] == props
    assert body["icon"] == {"type": "emoji", "emoji": "🎬"}
    assert body["children"] == children


def test_create_child_page_uses_page_parent_and_title(notion_stub):
    notion_stub.on("POST", r"pages", {"object": "page", "id": "w"})

    make_notion().create_child_page("parent", [{"type": "text", "text": {"content": "T"}}])

    body = notion_stub.calls[0].body
    assert body["parent"] == {"type": "page_id", "page_id": "parent"}
    assert body["properties"]["title"]["title"][0]["text"]["content"] == "T"
    assert "icon" not in body


def test_update_page_sends_only_given_fields(notion_stub):
    notion_stub.on("PATCH", r"pages/p1", {"object": "page", "id": "p1"})

    make_notion().update_page("p1", icon={"type": "emoji", "emoji": "🧪"})

    assert notion_stub.calls[0].body == {"icon": {"type": "emoji", "emoji": "🧪"}}


def test_archive_and_delete(notion_stub):
    notion_stub.on("PATCH", r"pages/p1", {"object": "page", "id": "p1"})
    notion_stub.on("DELETE", r"blocks/b1", {"object": "block", "id": "b1"})
    notion = make_notion()

    notion.archive_page("p1")
    notion.delete_block("b1")

    archive, delete = notion_stub.calls
    assert archive.body == {"archived": True}
    assert (delete.method, delete.path) == ("DELETE", "blocks/b1")
