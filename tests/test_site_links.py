"""Tests for config/site.yaml validation, live link verification, and research slug registration."""
from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from portfolio_sync import cli
from portfolio_sync.content import load_content
from portfolio_sync.research_agent import (
    GOOGLE_DOC_MIME,
    GeminiResearchAgent,
    GoogleDriveClient,
    ingest_research,
)
from portfolio_sync.site_links import (
    ExternalLink,
    RedirectRule,
    SiteConfig,
    SitePage,
    extract_notion_page_id,
    format_verification_markdown,
    load_site_config,
    register_research_page,
    suggest_unique_slug,
    validate_site_config,
    verify_site_links,
)
from samples import ALLOWED

ROOT = Path(__file__).resolve().parents[1]


def _notion_html(page_id: str | None) -> str:
    if page_id is None:
        return '<script type="application/json" data-notion-json-block>["requiredRedirectMetadata",null]</script>'
    return (
        '<script type="application/json" data-notion-json-block>'
        f'["requiredRedirectMetadata",{{"pageId":"{page_id}","requiresRedirect":false}}]'
        "</script>"
    )


def _mock_client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


# --------------------------------------------------------------- validation
def test_committed_site_yaml_is_valid():
    content, load_errors = load_content(ROOT)
    assert load_errors == []
    site_cfg = load_site_config(ROOT)
    assert validate_site_config(site_cfg, content) == []
    assert site_cfg.base_url == "https://www.fayedraza.dev"
    slugs = {p.slug for p in site_cfg.pages}
    assert {"", "my-projects", "all-projects", "paper-reviews", "delta-lake", "pagedattention-vllm"} <= slugs


def test_validate_site_config_rejects_reserved_slashes_duplicates_and_bad_ids():
    cfg = SiteConfig(
        base_url="http://not-https.example",
        redirects=(RedirectRule("ftp://bad", "http://also-bad"),),
        pages=(
            SitePage("Reserved", "projects"),
            SitePage("Nested", "my-projects/auth"),
            SitePage("Dup 1", "demo", page_id="not-a-uuid"),
            SitePage("Dup 2", "demo"),
        ),
        external_links=(ExternalLink("Resume", "http://insecure.example/r.pdf"),),
    )
    errors = validate_site_config(cfg)
    assert any("base_url must be an https://" in e for e in errors)
    assert any("reserved pathname on Notion" in e for e in errors)
    assert any("cannot contain '/'" in e for e in errors)
    assert any("duplicate slug 'demo'" in e for e in errors)
    assert any("not a valid 32-hex Notion ID" in e for e in errors)
    assert any("external_links" in e or "Resume" in e for e in errors)


def test_suggest_unique_slug_avoids_reserved_and_collisions():
    assert suggest_unique_slug("projects", set()) == "paper-projects"
    assert suggest_unique_slug("Delta Lake!", {"delta-lake"}) == "delta-lake-2"
    assert suggest_unique_slug("Delta Lake", {"delta-lake", "delta-lake-2"}) == "delta-lake-3"
    assert "/" not in suggest_unique_slug("a/b/c", set())


# ------------------------------------------------------------- verification
def test_extract_notion_page_id_parses_valid_and_null():
    assert extract_notion_page_id(_notion_html("447d0721-050a-81d4-9cb9-dda1a0fb3a6f")) == (
        "447d0721050a81d49cb9dda1a0fb3a6f"
    )
    assert extract_notion_page_id(_notion_html(None)) is None
    assert extract_notion_page_id("<html>nothing here</html>") is None


def test_verify_site_links_handles_pass_and_failure_cases():
    home_id = "447d0721-050a-81d4-9cb9-dda1a0fb3a6f"
    proj_id = "447d0721-050a-8127-b446-fab4ddfcdcb4"
    wrong_id = "447d0721-050a-810d-ba4e-d6e91016044b"
    new_paper_id = "448d0721-050a-815e-9539-cca9674cbb4f"

    cfg = SiteConfig(
        base_url="https://www.example.dev",
        redirects=(
            RedirectRule("https://example.dev/", "https://www.example.dev/"),
            RedirectRule("http://example.dev/", "https://www.example.dev/"),
        ),
        pages=(
            SitePage("Home", "", page_id=home_id.replace("-", "")),
            SitePage("Wrong Target", "my-projects", page_id=proj_id.replace("-", "")),
            SitePage("Missing Slug", "unconfigured-slug"),
            SitePage("New Paper", "new-paper", page_id=None),
        ),
        external_links=(
            ExternalLink("Resume PDF", "https://files.example.dev/resume.pdf"),
            ExternalLink("Broken Link", "https://files.example.dev/missing.pdf"),
        ),
    )

    def handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if url == "https://example.dev/":
            return httpx.Response(301, headers={"location": "https://www.example.dev/"})
        if url == "http://example.dev/":
            return httpx.Response(200, text="no redirect")
        if url == "https://www.example.dev/":
            return httpx.Response(200, text=_notion_html(home_id))
        if url == "https://www.example.dev/my-projects":
            return httpx.Response(200, text=_notion_html(wrong_id))
        if url == "https://www.example.dev/unconfigured-slug":
            return httpx.Response(200, text=_notion_html(None))
        if url == "https://www.example.dev/new-paper":
            return httpx.Response(200, text=_notion_html(new_paper_id))
        if url == "https://files.example.dev/resume.pdf":
            return httpx.Response(200, content=b"%PDF-1.4")
        return httpx.Response(404)

    results = verify_site_links(cfg, client=_mock_client(handler))
    by_name = {r.name: r for r in results}

    assert by_name["https://example.dev/ → https://www.example.dev/"].ok is True
    assert by_name["http://example.dev/ → https://www.example.dev/"].ok is False
    assert by_name["Home"].ok is True
    assert by_name["Wrong Target"].ok is False
    assert "wrong pageId" in by_name["Wrong Target"].detail
    assert by_name["Missing Slug"].ok is False
    assert "did not resolve" in by_name["Missing Slug"].detail
    assert by_name["New Paper"].ok is True
    assert "(unpinned)" in by_name["New Paper"].detail
    assert by_name["Resume PDF"].ok is True
    assert by_name["Broken Link"].ok is False

    md = format_verification_markdown(cfg, results)
    assert "FAIL: 4/8" in md
    assert "| ✅ | page | Home |" in md
    assert "| ❌ | page | Wrong Target |" in md


# ------------------------------------------------ research slug registration
def test_register_research_page_appends_to_site_yaml_and_is_idempotent(tmp_path):
    site_file = tmp_path / "config/site.yaml"
    site_file.parent.mkdir(parents=True)
    site_file.write_text(
        "base_url: https://www.example.dev\n"
        "pages:\n"
        "  - name: Home\n"
        "    slug: \"\"\n"
        "    page_id: 447d0721050a81d49cb9dda1a0fb3a6f\n"
        "\n"
        "external_links:\n"
        "  - name: Resume\n"
        "    url: https://example.dev/r.pdf\n",
        encoding="utf-8",
    )

    url1 = register_research_page(
        tmp_path,
        title="Attention Is All You Need",
        slug="attention-is-all-you-need",
        research_key="attention-is-all-you-need",
    )
    assert url1 == "https://www.example.dev/attention-is-all-you-need"

    # Re-registering the same research_key does not duplicate the entry
    url2 = register_research_page(
        tmp_path,
        title="Attention Is All You Need",
        slug="attention-is-all-you-need-2",
        research_key="attention-is-all-you-need",
    )
    assert url2 == url1

    cfg = load_site_config(tmp_path)
    assert validate_site_config(cfg) == []
    assert [p.slug for p in cfg.pages] == ["", "attention-is-all-you-need"]
    assert cfg.external_links[0].name == "Resume"


def test_ingest_research_suggests_and_registers_slug_in_site_yaml(tmp_path):
    site_file = tmp_path / "config/site.yaml"
    site_file.parent.mkdir(parents=True)
    site_file.write_text(
        "base_url: https://www.fayedraza.dev\n"
        "pages:\n"
        "  - name: Home\n"
        "    slug: \"\"\n"
        "    page_id: 447d0721050a81d49cb9dda1a0fb3a6f\n",
        encoding="utf-8",
    )

    def drive_handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/files"):
            return httpx.Response(200, json={"files": [{"id": "d1", "name": "FlashAttention"}]})
        if req.url.path.endswith("/files/d1/export"):
            return httpx.Response(200, text="Notes on FlashAttention.")
        return httpx.Response(404)

    def gemini_handler(req: httpx.Request) -> httpx.Response:
        import json

        reply = {
            "key": "flash-attention",
            "slug": "flash-attention",
            "title": "FlashAttention: Fast and Memory-Efficient Exact Attention",
            "icon": "⚡",
            "authors": ["Tri Dao"],
            "date": "2022",
            "url": "https://arxiv.org/abs/2205.14135",
            "topics": ["Attention", "GPUs"],
            "body": "## Overview\n\nIO-aware exact attention.",
        }
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": json.dumps(reply)}]}}]},
        )

    items = ingest_research(
        root=tmp_path,
        drive=GoogleDriveClient("tok", client=_mock_client(drive_handler)),
        agent=GeminiResearchAgent("key", client=_mock_client(gemini_handler)),
        allowed=ALLOWED,
        folder_id="folder-1",
        fetch_arxiv=False,
    )
    assert len(items) == 1
    assert items[0].suggested_slug == "flash-attention"
    assert items[0].suggested_url == "https://www.fayedraza.dev/flash-attention"

    cfg = load_site_config(tmp_path)
    content, errs = load_content(tmp_path)
    assert errs == []
    assert validate_site_config(cfg, content) == []
    assert any(p.slug == "flash-attention" and p.research_key == "flash-attention" for p in cfg.pages)


def test_cli_verify_links_writes_summary_and_returns_exit_code(tmp_path, monkeypatch):
    site_file = tmp_path / "config/site.yaml"
    site_file.parent.mkdir(parents=True)
    site_file.write_text(
        "base_url: https://www.example.dev\n"
        "pages:\n"
        "  - name: Home\n"
        "    slug: \"\"\n"
        "    page_id: 447d0721050a81d49cb9dda1a0fb3a6f\n",
        encoding="utf-8",
    )
    summary = tmp_path / "summary.md"

    from portfolio_sync import cli as cli_mod
    from portfolio_sync.site_links import LinkCheckResult

    monkeypatch.setattr(
        cli_mod,
        "verify_site_links",
        lambda cfg, timeout=15.0: [
            LinkCheckResult("page", "Home", "https://www.example.dev/", True, "HTTP 200")
        ],
    )
    assert cli.main(["--repo", str(tmp_path), "verify-links", "--summary", str(summary)]) == 0
    assert "PASS: 1/1" in summary.read_text(encoding="utf-8")

    monkeypatch.setattr(
        cli_mod,
        "verify_site_links",
        lambda cfg, timeout=15.0: [
            LinkCheckResult("page", "Home", "https://www.example.dev/", False, "HTTP 404")
        ],
    )
    assert cli.main(["--repo", str(tmp_path), "verify-links"]) == 1
