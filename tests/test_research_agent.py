"""Tests for the Google Drive -> Gemini research paper ingest agent and workflow."""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import httpx
import pytest
import yaml

from portfolio_sync import cli
from portfolio_sync.changes import diff_changeset
from portfolio_sync.content import Content, load_content, validate
from portfolio_sync.research_agent import (
    GOOGLE_DOC_MIME,
    INGESTED_LEDGER,
    DriveDoc,
    GeminiResearchAgent,
    GoogleDriveClient,
    ResearchAgentError,
    clean_exported_markdown,
    extract_arxiv_id,
    fetch_arxiv_metadata,
    ingest_research,
    load_ledger,
    normalize_draft,
)
from samples import ALLOWED, CONFIG_YAML

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "research-ingest.yml"

ARXIV_ATOM = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <title>Attention Is All
      You Need</title>
    <published>2017-06-12T17:57:34Z</published>
    <summary>We propose a new simple network architecture, the Transformer.</summary>
    <author><name>Ashish Vaswani</name></author>
    <author><name>Noam Shazeer</name></author>
  </entry>
</feed>
"""


def _mock_client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


# --------------------------------------------------------------- Drive client
def test_drive_client_lists_docs_across_pages_and_exports_markdown():
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append((req.method, req.url.path, dict(req.url.params)))
        assert req.headers["Authorization"] == "Bearer tok-123"
        if req.url.path.endswith("/files"):
            if "pageToken" not in req.url.params:
                return httpx.Response(200, json={
                    "files": [{"id": "d1", "name": "Doc 1", "webViewLink": "https://docs.google.com/d/d1"}],
                    "nextPageToken": "p2",
                })
            return httpx.Response(200, json={
                "files": [{"id": "d2", "name": "Doc 2"}],
            })
        if req.url.path.endswith("/d1/export"):
            return httpx.Response(200, text="# Notes\n\nLink: https://arxiv.org/abs/1706.03762\n")
        if req.url.path.endswith("/d2/export"):
            if req.url.params.get("mimeType") == "text/markdown":
                return httpx.Response(415, text="unsupported")
            return httpx.Response(200, text="Plain text fallback")
        return httpx.Response(404)

    drive = GoogleDriveClient("tok-123", client=_mock_client(handler))
    docs = drive.list_docs("folder-abc")
    assert [d.id for d in docs] == ["d1", "d2"]
    assert "Link: https://arxiv.org/abs/1706.03762" in drive.export_markdown("d1")
    assert drive.export_markdown("d2") == "Plain text fallback"


def test_drive_client_get_doc_rejects_non_google_doc():
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"id": "f1", "name": "slides.pdf", "mimeType": "application/pdf"})

    drive = GoogleDriveClient("tok", client=_mock_client(handler))
    with pytest.raises(ResearchAgentError, match="not a Google Doc"):
        drive.get_doc("f1")


# --------------------------------------------------------------- arXiv helper
@pytest.mark.parametrize("text, expected", [
    ("Read https://arxiv.org/abs/1706.03762v7 today", "1706.03762v7"),
    ("PDF: https://arxiv.org/pdf/2401.12345.pdf", "2401.12345"),
    ("No arxiv here https://example.com/paper", None),
])
def test_extract_arxiv_id(text, expected):
    assert extract_arxiv_id(text) == expected


def test_fetch_arxiv_metadata_parses_atom_and_handles_failure():
    ok = _mock_client(lambda req: httpx.Response(200, text=ARXIV_ATOM))
    meta = fetch_arxiv_metadata("https://arxiv.org/abs/1706.03762", client=ok)
    assert meta["title"] == "Attention Is All You Need"
    assert meta["authors"] == ["Ashish Vaswani", "Noam Shazeer"]
    assert meta["date"] == "2017-06-12"
    assert meta["url"] == "https://arxiv.org/abs/1706.03762"

    fail = _mock_client(lambda req: httpx.Response(503, text="down"))
    assert fetch_arxiv_metadata("https://arxiv.org/abs/1706.03762", client=fail) is None


# --------------------------------------------------------------- Gemini agent
def test_gemini_agent_uses_header_auth_and_parses_structured_json():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["url"] = str(req.url)
        seen["key"] = req.headers.get("x-goog-api-key")
        seen["body"] = json.loads(req.content)
        reply = {
            "key": "attention-is-all-you-need",
            "title": "Attention Is All You Need",
            "summary": "Introduces self-attention.",
            "body": "## Overview\n\nTransformers remove recurrence.",
        }
        return httpx.Response(200, json={
            "candidates": [{"content": {"parts": [{"text": json.dumps(reply)}]}}]
        })

    agent = GeminiResearchAgent("gem-key-xyz", model="gemini-2.5-flash", client=_mock_client(handler))
    out = agent.draft_paper(
        doc=DriveDoc("d1", "Transformer Notes"),
        doc_markdown="Great paper: https://arxiv.org/abs/1706.03762",
        existing_keys=set(),
        existing_titles=set(),
    )
    assert "gem-key-xyz" not in seen["url"]
    assert seen["key"] == "gem-key-xyz"
    assert seen["body"]["generationConfig"]["responseMimeType"] == "application/json"
    assert out["key"] == "attention-is-all-you-need"


def test_clean_exported_markdown_strips_google_docs_base64_images():
    raw = (
        "# Paper Notes\n\n"
        "Main point.\n\n"
        "![][image1]\n\n"
        "![inline](data:image/jpeg;base64,/9j/4AAQSkZJRg==)\n\n"
        "[image1]: <data:image/png;base64," + ("A" * 50_000) + ">\n"
    )
    cleaned = clean_exported_markdown(raw)
    assert "data:image" not in cleaned
    assert "[image1]" not in cleaned
    assert "Main point." in cleaned
    assert len(cleaned) < 200


def test_gemini_agent_retries_on_timeout_and_503(monkeypatch):
    from portfolio_sync import research_agent

    sleeps: list[float] = []
    monkeypatch.setattr(research_agent.time, "sleep", sleeps.append)

    attempts = {"n": 0}
    reply = {"key": "p", "title": "Paper", "summary": "Short.", "body": "## Notes\n\nHi."}

    def handler(req: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise httpx.ReadTimeout("timed out")
        if attempts["n"] == 2:
            return httpx.Response(503, text="overloaded")
        return httpx.Response(200, json={
            "candidates": [{"content": {"parts": [{"text": json.dumps(reply)}]}}]
        })

    agent = GeminiResearchAgent("k", client=_mock_client(handler), max_retries=2, fallback_models=())
    out = agent.draft_paper(
        doc=DriveDoc("d1", "Doc"), doc_markdown="Notes", existing_keys=set(), existing_titles=set()
    )
    assert out["key"] == "p"
    assert attempts["n"] == 3
    assert sleeps == [5, 15]


def test_gemini_agent_falls_back_to_next_model_on_503_and_404(monkeypatch):
    from portfolio_sync import research_agent

    sleeps: list[float] = []
    monkeypatch.setattr(research_agent.time, "sleep", sleeps.append)

    seen_models: list[str] = []
    reply = {"key": "p", "title": "Paper", "summary": "Short.", "body": "## Notes\n\nHi."}

    def handler(req: httpx.Request) -> httpx.Response:
        model = req.url.path.split("/models/", 1)[1].split(":", 1)[0]
        seen_models.append(model)
        if model == "gemini-flash-latest":
            return httpx.Response(503, text="high demand")
        if model == "gemini-3.5-flash-lite":
            return httpx.Response(404, text="not found")
        return httpx.Response(200, json={
            "candidates": [{"content": {"parts": [{"text": json.dumps(reply)}]}}]
        })

    agent = GeminiResearchAgent(
        "k",
        model="gemini-flash-latest",
        client=_mock_client(handler),
        max_retries=1,
        fallback_models=("gemini-3.5-flash-lite", "gemini-3.5-flash"),
    )
    out = agent.draft_paper(
        doc=DriveDoc("d1", "Doc"), doc_markdown="Notes", existing_keys=set(), existing_titles=set()
    )
    assert out["key"] == "p"
    # Retried primary once (503), skipped retries on 404, succeeded on 3rd model
    assert seen_models == [
        "gemini-flash-latest",
        "gemini-flash-latest",
        "gemini-3.5-flash-lite",
        "gemini-3.5-flash",
    ]
    assert sleeps == [5]


def test_normalize_draft_handles_collisions_and_fallbacks():
    fm, body = normalize_draft(
        {
            "key": "Attention Is All You Need!",
            "title": "Attention Is All You Need",
            "summary": "word " * 80,
            "url": "not-a-url",
            "date": "not-a-date",
            "topics": ["NLP", "NLP", "Transformers"],
            "body": "## Takeaways\n\n- Fast.",
        },
        doc=DriveDoc("d1", "Doc"),
        doc_markdown="Link: https://example.org/paper.pdf",
        existing_keys={"attention-is-all-you-need"},
        existing_titles={"Attention Is All You Need"},
    )
    assert fm["key"] == "attention-is-all-you-need-2"
    assert fm["title"] == "Attention Is All You Need (2)"
    assert len(fm["summary"]) <= 300
    assert fm["url"] == "https://example.org/paper.pdf"
    assert "date" not in fm
    assert fm["topics"] == ["NLP", "Transformers"]
    assert "## Takeaways" in body


# ----------------------------------------------------------- end-to-end ingest
def _make_ingest_clients(docs_map: dict[str, tuple[str, str]]):
    def drive_handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/files"):
            return httpx.Response(200, json={
                "files": [
                    {"id": did, "name": name, "webViewLink": f"https://docs.google.com/document/d/{did}"}
                    for did, (name, _) in docs_map.items()
                ]
            })
        for did, (name, text) in docs_map.items():
            if req.url.path.endswith(f"/files/{did}"):
                return httpx.Response(200, json={
                    "id": did, "name": name, "mimeType": GOOGLE_DOC_MIME,
                    "webViewLink": f"https://docs.google.com/document/d/{did}",
                })
            if req.url.path.endswith(f"/files/{did}/export"):
                return httpx.Response(200, text=text)
        return httpx.Response(404)

    def gemini_handler(req: httpx.Request) -> httpx.Response:
        prompt = json.loads(req.content)["contents"][0]["parts"][0]["text"]
        if "Doc Alpha" in prompt:
            reply = {
                "key": "attention-is-all-you-need",
                "title": "Attention Is All You Need",
                "icon": "⚡",
                "authors": ["Ashish Vaswani", "Noam Shazeer"],
                "venue": "NeurIPS 2017",
                "date": "2017-06-12",
                "summary": "Replaces recurrence with multi-head self-attention.",
                "url": "https://arxiv.org/abs/1706.03762",
                "topics": ["Transformers", "NLP"],
                "body": "## Overview\n\nMy notes on attention.",
            }
        else:
            reply = {
                "key": "lora-low-rank",
                "title": "LoRA: Low-Rank Adaptation",
                "icon": "🧠",
                "date": "2021",
                "summary": "Freezes base weights and injects low-rank matrices.",
                "url": "https://arxiv.org/abs/2106.09685",
                "topics": ["LLMs", "Fine-tuning"],
                "body": "## Key Points\n\n- Cuts trainable parameters sharply.",
            }
        return httpx.Response(200, json={
            "candidates": [{"content": {"parts": [{"text": json.dumps(reply)}]}}]
        })

    return (
        GoogleDriveClient("tok", client=_mock_client(drive_handler)),
        GeminiResearchAgent("key", client=_mock_client(gemini_handler)),
    )


def test_ingest_research_writes_valid_files_updates_ledger_and_is_idempotent(tmp_path):
    drive, agent = _make_ingest_clients({
        "doc-1": ("Doc Alpha", "Paper: https://arxiv.org/abs/1706.03762\n- Self-attention"),
        "doc-2": ("Doc Beta", "Paper: https://arxiv.org/abs/2106.09685\n- Low rank"),
        "doc-empty": ("Empty Doc", "   \n"),
    })

    # Dry run writes nothing
    preview = ingest_research(
        root=tmp_path, drive=drive, agent=agent, allowed=ALLOWED,
        folder_id="folder-1", dry_run=True, fetch_arxiv=False,
    )
    assert len(preview) == 2
    assert not (tmp_path / "content/research").exists()

    # Real run skipping doc-2 (as if already in an open PR)
    first = ingest_research(
        root=tmp_path, drive=drive, agent=agent, allowed=ALLOWED,
        folder_id="folder-1", skip_ids={"doc-2"}, fetch_arxiv=False,
    )
    assert [i.key for i in first] == ["attention-is-all-you-need"]
    assert (tmp_path / "content/research/attention-is-all-you-need.md").is_file()
    assert "doc-1" in load_ledger(tmp_path)
    assert "doc-2" not in load_ledger(tmp_path)

    # Second run picks up only doc-2 and skips doc-1 from ledger
    second = ingest_research(
        root=tmp_path, drive=drive, agent=agent, allowed=ALLOWED,
        folder_id="folder-1", fetch_arxiv=False,
    )
    assert [i.key for i in second] == ["lora-low-rank"]
    assert set(load_ledger(tmp_path)) == {"doc-1", "doc-2"}

    # Third run finds nothing new
    third = ingest_research(
        root=tmp_path, drive=drive, agent=agent, allowed=ALLOWED,
        folder_id="folder-1", fetch_arxiv=False,
    )
    assert third == []

    # Resulting content passes full loader + validator
    content, errors = load_content(tmp_path)
    assert errors == []
    assert validate(content, ALLOWED) == []
    assert set(content.research) == {"attention-is-all-you-need", "lora-low-rank"}


def test_diff_changeset_ignores_ingested_ledger():
    cs = diff_changeset(Content(), [("M", INGESTED_LEDGER)], lambda _: None)
    assert cs.is_empty()
    assert cs.notes == []


def test_cli_ingest_research_missing_env_returns_exit_2(tmp_path, capsys):
    cfg = tmp_path / "config/notion.yaml"
    cfg.parent.mkdir()
    cfg.write_text(CONFIG_YAML, encoding="utf-8")
    code = cli.main(["--repo", str(tmp_path), "ingest-research"])
    _, err = capsys.readouterr()
    assert code == 2
    assert "GOOGLE_DRIVE_FOLDER_ID" in err


# ----------------------------------------------------------- workflow checks
def test_research_ingest_workflow_is_valid_and_safe():
    text = WORKFLOW.read_text(encoding="utf-8")
    wf = yaml.safe_load(text)
    triggers = wf[True]
    assert "schedule" in triggers and len(triggers["schedule"]) == 1
    assert triggers["schedule"][0]["cron"].split()[0] != "0"
    assert "workflow_dispatch" in triggers
    assert "doc_id" in triggers["workflow_dispatch"]["inputs"]
    assert triggers["workflow_dispatch"]["inputs"]["dry_run"]["default"] is False

    for job_name, job in wf["jobs"].items():
        for step in job.get("steps", []):
            run = step.get("run", "")
            assert "secrets." not in run, f"{job_name}/{step.get('name')} puts secrets in run:"
            # Verify every inline python heredoc parses cleanly.
            if "<<'PY'" in run:
                lines = run.splitlines()
                start = next(i for i, line in enumerate(lines) if "<<'PY'" in line)
                end = next(i for i in range(start + 1, len(lines)) if lines[i].strip() == "PY")
                ast.parse("\n".join(lines[start + 1:end]))
            # Preflight must never print secret values.
            if step.get("id") == "preflight":
                for line in run.splitlines():
                    if re.search(r"\$\{?(?:GOOGLE_SERVICE_ACCOUNT_JSON|GEMINI_API_KEY)\b", line):
                        assert "-z" in line and not line.lstrip().startswith(("echo", "printf")), line
