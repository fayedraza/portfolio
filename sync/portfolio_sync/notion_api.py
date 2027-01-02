"""Minimal Notion REST wrapper on notion-client's generic request(), with retries."""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Iterator

import httpx
from notion_client import Client
from notion_client.errors import HTTPResponseError

RETRY_STATUSES = {429, 500, 502, 503, 504}
MAX_CHILDREN_PER_CALL = 100


class Notion:
    def __init__(self, token: str, notion_version: str, *, max_retries: int = 5):
        self._client = Client(auth=token, notion_version=notion_version)
        self._max_retries = max_retries

    def _call(self, method: str, path: str, *, query: dict | None = None, body: dict | None = None,
              form_data: dict | None = None) -> Any:
        attempt = 0
        while True:
            try:
                return self._client.request(path=path, method=method, query=query, body=body, form_data=form_data)
            except HTTPResponseError as exc:
                status = getattr(exc, "status", None)
                if status not in RETRY_STATUSES or attempt >= self._max_retries:
                    raise
                time.sleep(min(2 ** attempt, 30))
                attempt += 1

    def _paginate(self, method: str, path: str, *, extra: dict[str, Any] | None = None) -> Iterator[dict]:
        cursor = None
        while True:
            params: dict[str, Any] = {"page_size": 100}
            if extra:
                params.update(extra)
            if cursor:
                params["start_cursor"] = cursor
            if method == "GET":
                resp = self._call("GET", path, query=params)
            else:
                resp = self._call(method, path, body=params)
            yield from resp.get("results", [])
            if not resp.get("has_more"):
                return
            cursor = resp.get("next_cursor")

    # Reads
    def query_data_source(self, data_source_id: str) -> list[dict]:
        return list(self._paginate("POST", f"data_sources/{data_source_id}/query"))

    def children(self, block_id: str) -> list[dict]:
        return list(self._paginate("GET", f"blocks/{block_id}/children"))

    def retrieve_page(self, page_id: str) -> dict:
        return self._call("GET", f"pages/{page_id}")

    def retrieve_data_source(self, data_source_id: str) -> dict:
        return self._call("GET", f"data_sources/{data_source_id}")

    def retrieve_database(self, database_id: str) -> dict:
        return self._call("GET", f"databases/{database_id}")

    def list_custom_emojis(self, name: str | None = None) -> list[dict]:
        extra = {"name": name} if name else None
        return list(self._paginate("GET", "custom_emojis", extra=extra))

    def download(self, url: str) -> bytes:
        """Fetch a Notion-hosted file from its signed URL. Never send the token there."""
        response = httpx.get(url, timeout=30, follow_redirects=True)
        response.raise_for_status()
        return response.content

    # Writes
    def upload_pdf(self, path: Path) -> str:
        """Upload a PDF and return its ID. It expires unless it is attached to a block within an hour."""
        kind = "application/pdf"
        upload = self._call("POST", "file_uploads", body={"filename": path.name, "content_type": kind})
        self._call("POST", f"file_uploads/{upload['id']}/send",
                   form_data={"file": (path.name, path.read_bytes(), kind)})
        return upload["id"]

    def create_row(self, data_source_id: str, properties: dict, *, icon: dict | None = None,
                   children: list[dict] | None = None) -> dict:
        body: dict[str, Any] = {
            "parent": {"type": "data_source_id", "data_source_id": data_source_id},
            "properties": properties,
        }
        if icon:
            body["icon"] = icon
        if children:
            body["children"] = children
        return self._call("POST", "pages", body=body)

    def create_child_page(
        self,
        parent_page_id: str,
        title_rich: list[dict],
        *,
        icon: dict | None = None,
        children: list[dict] | None = None,
    ) -> dict:
        body: dict[str, Any] = {
            "parent": {"type": "page_id", "page_id": parent_page_id},
            "properties": {"title": {"title": title_rich}},
        }
        if icon:
            body["icon"] = icon
        if children:
            body["children"] = children
        return self._call("POST", "pages", body=body)

    def update_page(self, page_id: str, *, properties: dict | None = None, icon: dict | None = None) -> dict:
        body: dict[str, Any] = {}
        if properties:
            body["properties"] = properties
        if icon:
            body["icon"] = icon
        return self._call("PATCH", f"pages/{page_id}", body=body)

    def update_database(
        self,
        database_id: str,
        *,
        title_rich: list[dict] | None = None,
        icon: dict | None = None,
    ) -> dict:
        body: dict[str, Any] = {}
        if title_rich is not None:
            body["title"] = title_rich
        if icon is not None:
            body["icon"] = icon
        return self._call("PATCH", f"databases/{database_id}", body=body)

    def update_data_source(
        self,
        data_source_id: str,
        *,
        title_rich: list[dict] | None = None,
        icon: dict | None = None,
    ) -> dict:
        body: dict[str, Any] = {}
        if title_rich is not None:
            body["title"] = title_rich
        if icon is not None:
            body["icon"] = icon
        return self._call("PATCH", f"data_sources/{data_source_id}", body=body)

    def archive_page(self, page_id: str) -> dict:
        return self._call("PATCH", f"pages/{page_id}", body={"archived": True})

    def restore_page(self, page_id: str) -> dict:
        return self._call("PATCH", f"pages/{page_id}", body={"in_trash": False})

    def move_page(self, page_id: str, parent_page_id: str) -> dict:
        return self._call(
            "POST",
            f"pages/{page_id}/move",
            body={"parent": {"type": "page_id", "page_id": parent_page_id}},
        )

    def append_children(
        self,
        block_id: str,
        children: list[dict],
        *,
        after: str | None = None,
        position: dict | None = None,
    ) -> list[dict]:
        created: list[dict] = []
        for i in range(0, len(children), MAX_CHILDREN_PER_CALL):
            body: dict[str, Any] = {"children": children[i:i + MAX_CHILDREN_PER_CALL]}
            if after:
                body["after"] = after
            elif position and i == 0:
                body["position"] = position
            results = self._call("PATCH", f"blocks/{block_id}/children", body=body).get("results", [])
            created += results
            if (after or position) and results:
                after = results[-1]["id"]
        return created

    def update_block(self, block_id: str, payload: dict) -> dict:
        return self._call("PATCH", f"blocks/{block_id}", body=payload)

    def delete_block(self, block_id: str) -> dict:
        return self._call("DELETE", f"blocks/{block_id}")
