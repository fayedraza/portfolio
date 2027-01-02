"""The Notion wrapper over the real notion-client, against a fake HTTP transport (no network, no token)."""
from __future__ import annotations

import pytest
from notion_client.errors import APIResponseError, HTTPResponseError

from portfolio_sync import notion_api
from portfolio_sync.notion_api import Notion

TOKEN = "test-token-not-real"
VERSION = "2025-09-03"


@pytest.fixture
def sleeps(monkeypatch) -> list[float]:
    recorded: list[float] = []
    monkeypatch.setattr(notion_api.time, "sleep", recorded.append)
    return recorded


def _page(results, cursor=None):
    return 200, {"object": "list", "results": results, "has_more": cursor is not None, "next_cursor": cursor}


def test_sends_auth_and_version_headers(fake_notion):
    fake_notion.add("GET", "pages/p1", (200, {"object": "page", "id": "p1"}))
    assert Notion(TOKEN, VERSION).retrieve_page("p1")["id"] == "p1"
    (req,) = fake_notion.requests
    assert req.headers["Authorization"] == f"Bearer {TOKEN}"
    assert req.headers["Notion-Version"] == VERSION


def test_query_data_source_paginates_with_post_body(fake_notion):
    fake_notion.add(
        "POST", "data_sources/ds1/query",
        _page([{"id": "a"}, {"id": "b"}], cursor="c2"),
        _page([{"id": "c"}]),
    )
    rows = Notion(TOKEN, VERSION).query_data_source("ds1")
    assert [r["id"] for r in rows] == ["a", "b", "c"]
    first, second = fake_notion.calls("POST", "data_sources/ds1/query")
    assert first.body == {"page_size": 100}
    assert second.body == {"page_size": 100, "start_cursor": "c2"}


def test_children_paginates_with_query_params(fake_notion):
    fake_notion.add("GET", "blocks/b1/children", _page([{"id": "x"}], cursor="n1"), _page([{"id": "y"}]))
    blocks = Notion(TOKEN, VERSION).children("b1")
    assert [b["id"] for b in blocks] == ["x", "y"]
    first, second = fake_notion.calls("GET", "blocks/b1/children")
    assert first.query == {"page_size": "100"}
    assert second.query == {"page_size": "100", "start_cursor": "n1"}
    assert first.body is None


def test_retries_rate_limits_then_succeeds(fake_notion, sleeps, notion_error_reply):
    fake_notion.add(
        "GET", "pages/p1",
        notion_error_reply(429, "rate_limited"),
        notion_error_reply(503, "service_unavailable"),
        (200, {"object": "page", "id": "p1"}),
    )
    assert Notion(TOKEN, VERSION).retrieve_page("p1")["id"] == "p1"
    assert len(fake_notion.calls("GET", "pages/p1")) == 3
    assert sleeps == [1, 2]


def test_gives_up_after_max_retries(fake_notion, sleeps, notion_error_reply):
    fake_notion.add("GET", "pages/p1", notion_error_reply(429, "rate_limited"))
    with pytest.raises(HTTPResponseError):
        Notion(TOKEN, VERSION, max_retries=2).retrieve_page("p1")
    assert len(fake_notion.calls("GET", "pages/p1")) == 3
    assert sleeps == [1, 2]


def test_does_not_retry_client_errors(fake_notion, sleeps, notion_error_reply):
    fake_notion.add("PATCH", "pages/p1", notion_error_reply(400, "validation_error", "bad property"))
    with pytest.raises(APIResponseError) as info:
        Notion(TOKEN, VERSION).update_page("p1", properties={"Name": {}})
    assert info.value.status == 400
    assert len(fake_notion.requests) == 1
    assert sleeps == []


def test_append_children_chunks_by_100_and_chains_after(fake_notion):
    def echo(req):
        start = len(fake_notion.calls("PATCH", "blocks/parent/children")) - 1
        return 200, {"object": "list", "results": [{"id": f"new{start}-{i}"} for i in range(len(req.body["children"]))]}

    fake_notion.add("PATCH", "blocks/parent/children", echo)
    blocks = [{"type": "paragraph", "paragraph": {"rich_text": []}} for _ in range(150)]
    created = Notion(TOKEN, VERSION).append_children("parent", blocks, after="anchor")

    assert len(created) == 150
    first, second = fake_notion.calls("PATCH", "blocks/parent/children")
    assert len(first.body["children"]) == 100 and first.body["after"] == "anchor"
    assert len(second.body["children"]) == 50 and second.body["after"] == "new0-99"


def test_append_children_supports_position_start(fake_notion):
    fake_notion.add("PATCH", "blocks/parent/children", (200, {"object": "list", "results": [{"id": "top"}]}))
    blocks = [{"type": "paragraph", "paragraph": {"rich_text": []}}]
    Notion(TOKEN, VERSION).append_children("parent", blocks, position={"type": "start"})
    (req,) = fake_notion.calls("PATCH", "blocks/parent/children")
    assert req.body["position"] == {"type": "start"}
    assert "after" not in req.body


def test_archive_page_only_sets_archived(fake_notion):
    fake_notion.add("PATCH", "pages/p9", (200, {"object": "page", "id": "p9", "archived": True}))
    Notion(TOKEN, VERSION).archive_page("p9")
    (req,) = fake_notion.requests
    assert req.body == {"archived": True}


def test_restore_page_sets_in_trash_false(fake_notion):
    fake_notion.add("PATCH", "pages/p9", (200, {"object": "page", "id": "p9", "in_trash": False}))
    Notion(TOKEN, VERSION).restore_page("p9")
    (req,) = fake_notion.requests
    assert req.body == {"in_trash": False}


def test_move_page_posts_page_parent(fake_notion):
    fake_notion.add("POST", "pages/p9/move", (200, {"object": "page", "id": "p9"}))
    Notion(TOKEN, VERSION).move_page("p9", "home1")
    (req,) = fake_notion.requests
    assert req.body == {"parent": {"type": "page_id", "page_id": "home1"}}


def test_unknown_route_is_an_error_not_a_network_call(fake_notion):
    with pytest.raises(APIResponseError):
        Notion(TOKEN, VERSION).retrieve_page("missing")


def test_list_custom_emojis_paginates(fake_notion):
    fake_notion.add(
        "GET", "custom_emojis",
        _page([{"id": "e1", "name": "github"}], cursor="c2"),
        _page([{"id": "e2", "name": "linkedin"}]),
    )
    emojis = Notion(TOKEN, VERSION).list_custom_emojis()
    assert [e["name"] for e in emojis] == ["github", "linkedin"]
    first, second = fake_notion.calls("GET", "custom_emojis")
    assert first.query == {"page_size": "100"}
    assert second.query == {"page_size": "100", "start_cursor": "c2"}


def test_list_custom_emojis_filters_by_name(fake_notion):
    fake_notion.add("GET", "custom_emojis", _page([{"id": "e1", "name": "github"}]))
    filtered = Notion(TOKEN, VERSION).list_custom_emojis(name="github")
    assert filtered == [{"id": "e1", "name": "github"}]
    (req,) = fake_notion.calls("GET", "custom_emojis")
    assert req.query == {"page_size": "100", "name": "github"}


def test_retrieve_and_update_database_and_data_source(fake_notion):
    fake_notion.add("GET", "data_sources/ds1", (200, {"object": "data_source", "id": "ds1"}))
    fake_notion.add("GET", "databases/db1", (200, {"object": "database", "id": "db1"}))
    fake_notion.add("PATCH", "databases/db1", (200, {"object": "database", "id": "db1"}))
    fake_notion.add("PATCH", "data_sources/ds1", (200, {"object": "data_source", "id": "ds1"}))

    client = Notion(TOKEN, VERSION)
    assert client.retrieve_data_source("ds1")["id"] == "ds1"
    assert client.retrieve_database("db1")["id"] == "db1"
    client.update_database(
        "db1",
        title_rich=[{"type": "text", "text": {"content": "My Projects"}}],
        icon={"type": "emoji", "emoji": "🗂️"},
    )
    client.update_data_source(
        "ds1",
        title_rich=[{"type": "text", "text": {"content": "My Projects"}}],
    )

    (db_patch,) = fake_notion.calls("PATCH", "databases/db1")
    assert db_patch.body == {
        "title": [{"type": "text", "text": {"content": "My Projects"}}],
        "icon": {"type": "emoji", "emoji": "🗂️"},
    }
    (ds_patch,) = fake_notion.calls("PATCH", "data_sources/ds1")
    assert ds_patch.body == {"title": [{"type": "text", "text": {"content": "My Projects"}}]}
