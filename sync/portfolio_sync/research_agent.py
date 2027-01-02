"""Ingest research paper review notes from Google Drive Docs via Gemini into content/research/."""
from __future__ import annotations

import datetime as _dt
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import httpx
import yaml

from .content import (
    PARTIAL_DATE_RE,
    RESEARCH_DIR,
    SLUG_RE,
    ContentError,
    load_content,
    parse_research,
    validate,
)
from .site_links import (
    DEFAULT_SITE_CONFIG_PATH,
    NOTION_RESERVED_SLUGS,
    load_site_config,
    register_research_page,
    suggest_unique_slug,
)

INGESTED_LEDGER = f"{RESEARCH_DIR}/.ingested.json"
DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.readonly"
DRIVE_API_BASE = "https://www.googleapis.com/drive/v3"
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
FALLBACK_GEMINI_MODELS = ("gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-3.6-flash")
GOOGLE_DOC_MIME = "application/vnd.google-apps.document"
GEMINI_RETRY_STATUSES = {429, 500, 502, 503, 504}
GEMINI_FALLBACK_STATUSES = GEMINI_RETRY_STATUSES | {404}
GEMINI_RETRY_DELAYS = (5, 15, 30)
MAX_DOC_CHARS = 60_000

_ARXIV_ID_RE = re.compile(
    r"https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/([0-9]{4}\.[0-9]{4,5}(?:v\d+)?|[a-z-]+/[0-9]{7})(?:\.pdf)?",
    re.I,
)
_HTTPS_URL_RE = re.compile(r"https://[^\s)>\]\"']+")
_NON_SLUG_RE = re.compile(r"[^a-z0-9]+")
_DATA_IMG_REF_RE = re.compile(r"^\[[^\]]+\]:\s*<?data:image/[^>\s]+>?\s*$", re.M | re.I)
_DATA_IMG_INLINE_RE = re.compile(r"!\[[^\]]*\]\(data:image/[^)]+\)", re.I)
_EMPTY_IMG_REF_USE_RE = re.compile(r"!\[\]\[image\d+\]", re.I)

_ATOM_NS = {"atom": "http://www.w3.org/2005/Atom"}


def clean_exported_markdown(text: str, *, max_chars: int = MAX_DOC_CHARS) -> str:
    """Strip giant base64 image blobs exported by Google Docs and bound input length."""
    cleaned = _DATA_IMG_REF_RE.sub("", text)
    cleaned = _DATA_IMG_INLINE_RE.sub("", cleaned)
    cleaned = _EMPTY_IMG_REF_USE_RE.sub("", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars].rstrip() + "\n\n[truncated]"
    return cleaned


class ResearchAgentError(Exception):
    """Failed to fetch from Google Drive or generate a research paper page."""


@dataclass(frozen=True)
class DriveDoc:
    id: str
    name: str
    created_time: str | None = None
    modified_time: str | None = None
    web_view_link: str | None = None


@dataclass(frozen=True)
class IngestedItem:
    doc_id: str
    doc_name: str
    doc_url: str | None
    key: str
    title: str
    source: str
    paper_url: str | None
    suggested_slug: str | None = None
    suggested_url: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# ------------------------------------------------------------ Google Drive
def service_account_token(service_account_json: str) -> str:
    """Exchange a Google service account JSON string (or file path) for a Drive bearer token."""
    raw = service_account_json.strip()
    if not raw:
        raise ResearchAgentError("GOOGLE_SERVICE_ACCOUNT_JSON is empty")
    if not raw.startswith("{") and Path(raw).is_file():
        raw = Path(raw).read_text(encoding="utf-8")
    try:
        info = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ResearchAgentError(f"GOOGLE_SERVICE_ACCOUNT_JSON is not valid JSON: {exc}") from exc
    if not isinstance(info, dict):
        raise ResearchAgentError("GOOGLE_SERVICE_ACCOUNT_JSON must be a JSON object")

    try:
        from google.auth.transport.requests import Request
        from google.oauth2 import service_account
    except ImportError as exc:
        raise ResearchAgentError(
            "google-auth is required for Google Drive authentication; install with `pip install '.[research]'`"
        ) from exc

    creds = service_account.Credentials.from_service_account_info(info, scopes=[DRIVE_SCOPE])
    creds.refresh(Request())
    if not creds.token:
        raise ResearchAgentError("Google service account authentication returned an empty token")
    return str(creds.token)


class GoogleDriveClient:
    """Read-only Google Drive REST v3 client for listing and exporting Google Docs."""

    def __init__(self, access_token: str, *, client: httpx.Client | None = None):
        self._headers = {"Authorization": f"Bearer {access_token}"}
        self._client = client or httpx.Client(timeout=30)
        self._owns_client = client is None

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def _get(self, url: str, *, params: dict[str, Any] | None = None) -> httpx.Response:
        resp = self._client.get(url, headers=self._headers, params=params)
        if resp.status_code >= 400:
            raise ResearchAgentError(f"Google Drive API error {resp.status_code}: {resp.text[:300]}")
        return resp

    def list_docs(self, folder_id: str) -> list[DriveDoc]:
        safe_id = folder_id.replace("'", "\\'")
        query = f"'{safe_id}' in parents and mimeType = '{GOOGLE_DOC_MIME}' and trashed = false"
        docs: list[DriveDoc] = []
        page_token: str | None = None
        while True:
            params: dict[str, Any] = {
                "q": query,
                "fields": "nextPageToken, files(id, name, createdTime, modifiedTime, webViewLink)",
                "orderBy": "createdTime asc",
                "pageSize": 100,
                "supportsAllDrives": "true",
                "includeItemsFromAllDrives": "true",
            }
            if page_token:
                params["pageToken"] = page_token
            data = self._get(f"{DRIVE_API_BASE}/files", params=params).json()
            for item in data.get("files") or []:
                docs.append(
                    DriveDoc(
                        id=str(item["id"]),
                        name=str(item.get("name") or item["id"]),
                        created_time=item.get("createdTime"),
                        modified_time=item.get("modifiedTime"),
                        web_view_link=item.get("webViewLink"),
                    )
                )
            page_token = data.get("nextPageToken")
            if not page_token:
                break
        return docs

    def get_doc(self, doc_id: str) -> DriveDoc:
        params = {
            "fields": "id, name, mimeType, createdTime, modifiedTime, webViewLink",
            "supportsAllDrives": "true",
        }
        item = self._get(f"{DRIVE_API_BASE}/files/{doc_id}", params=params).json()
        mime = item.get("mimeType")
        if mime and mime != GOOGLE_DOC_MIME:
            raise ResearchAgentError(f"Drive file {doc_id} is not a Google Doc (mimeType={mime!r})")
        return DriveDoc(
            id=str(item["id"]),
            name=str(item.get("name") or doc_id),
            created_time=item.get("createdTime"),
            modified_time=item.get("modifiedTime"),
            web_view_link=item.get("webViewLink"),
        )

    def export_markdown(self, doc_id: str) -> str:
        url = f"{DRIVE_API_BASE}/files/{doc_id}/export"
        resp = self._client.get(url, headers=self._headers, params={"mimeType": "text/markdown"})
        if resp.status_code in (400, 415):
            resp = self._get(url, params={"mimeType": "text/plain"})
        elif resp.status_code >= 400:
            raise ResearchAgentError(f"Google Drive export error {resp.status_code}: {resp.text[:300]}")
        return clean_exported_markdown(resp.text)


# ----------------------------------------------------------- arXiv grounding
def extract_arxiv_id(text: str) -> str | None:
    match = _ARXIV_ID_RE.search(text)
    return match.group(1) if match else None


def fetch_arxiv_metadata(text: str, *, client: httpx.Client | None = None) -> dict[str, Any] | None:
    """If the doc links to an arXiv paper, fetch verified title, authors, date and abstract."""
    arxiv_id = extract_arxiv_id(text)
    if not arxiv_id:
        return None
    owns = client is None
    http = client or httpx.Client(timeout=15)
    try:
        resp = http.get("https://export.arxiv.org/api/query", params={"id_list": arxiv_id})
        if resp.status_code != 200:
            return None
        root = ET.fromstring(resp.text)
        entry = root.find("atom:entry", _ATOM_NS)
        if entry is None:
            return None
        title = " ".join((entry.findtext("atom:title", "", _ATOM_NS) or "").split())
        if not title:
            return None
        authors = [
            " ".join((a.findtext("atom:name", "", _ATOM_NS) or "").split())
            for a in entry.findall("atom:author", _ATOM_NS)
        ]
        authors = [a for a in authors if a]
        published = (entry.findtext("atom:published", "", _ATOM_NS) or "").strip()[:10] or None
        abstract = " ".join((entry.findtext("atom:summary", "", _ATOM_NS) or "").split())
        return {
            "arxiv_id": arxiv_id,
            "title": title,
            "authors": authors,
            "date": published,
            "url": f"https://arxiv.org/abs/{arxiv_id}",
            "abstract": abstract[:1500],
        }
    except Exception:
        return None
    finally:
        if owns:
            http.close()


# -------------------------------------------------------------- Gemini agent
_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "required": ["key", "title", "body"],
    "properties": {
        "key": {
            "type": "STRING",
            "description": "Short lowercase hyphenated slug, e.g. attention-is-all-you-need.",
        },
        "slug": {
            "type": "STRING",
            "description": (
                "Short, clean custom URL slug for the live Notion site (e.g. delta-lake, pagedattention-vllm). "
                "Lowercase letters, numbers, and hyphens only (no slashes, <=60 chars, no Notion reserved pathnames)."
            ),
        },
        "title": {
            "type": "STRING",
            "description": "Exact title of the research paper.",
        },
        "icon": {
            "type": "STRING",
            "description": "A single relevant emoji (e.g. 📄, 🧠, ⚡, 🔍).",
        },
        "authors": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
            "description": "List of paper author full names in 'First Last' format, if known.",
        },
        "date": {
            "type": "STRING",
            "description": "Publication date as YYYY, YYYY-MM, or YYYY-MM-DD, if known.",
        },
        "url": {
            "type": "STRING",
            "description": "Direct https:// URL to the paper (prefer direct PDF or arXiv URL over paywalled redirects).",
        },
        "code": {
            "type": "STRING",
            "description": "Direct https:// URL to the paper's code repository, if mentioned.",
        },
        "topics": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
            "description": "2 to 5 concise topic tags (e.g. LLMs, Transformers, Agents).",
        },
        "body": {
            "type": "STRING",
            "description": (
                "Clean Markdown notes starting directly with ## Overview followed by other ## headings "
                "(e.g. ## Key Takeaways, ## Notes). Do not put summary text or a duplicate ## Citation section in body. "
                "Use $...$ inline LaTeX for math expressions and 2-space indented sub-bullets for analogies/examples under their concept bullet. "
                "Preserve all main points from the author's Google Doc accurately; do not invent claims."
            ),
        },
    },
}

_SYSTEM_PROMPT = """You turn a software engineer's personal Google Doc review notes about a research paper into a structured JSON record for a portfolio website.

Rules:
- Preserve every main point, critique, analogy, worked example, and insight from the user's Google Doc notes faithfully in clear, natural Markdown (`##` / `###` headings, paragraphs, `-` bullets with **bold lead-ins**, tables, quotes, code fences).
- Place analogies and worked examples as one-level indented sub-bullets (`  - **Analogy:** ...` or `  - **Example:** ...`) directly beneath the specific concept bullet they illustrate (at most one nesting level).
- Write from the perspective of a reviewer summarizing and describing the paper (e.g. "the authors introduce...", "the paper proposes..."), never as if the user authored the paper.
- Start `body` directly with `## Overview` — do NOT include a top-level `# Title`, frontmatter, a pre-overview summary/blurb, or a duplicate `## Citation` / author-list section anywhere in `body` (the renderer adds the title, `**Authors:**` list, date, topics, and links header automatically from frontmatter).
- List `authors` as full `First Last` names (never `Last, F.`). Keep `date` (do not emit `venue` or `summary`). Prefer direct PDF or arXiv links for `url` when available.
- Format inline mathematical variables and equations using clean LaTeX wrapped in single `$...$` (e.g. `$q$`, `$K$`, `$\\text{softmax}\\left(\\frac{q_t K^\\top}{\\sqrt{d_k}}\\right) \\cdot V$`) so Notion renders them as native inline equations. Use standard LaTeX (`\\frac`, `\\cdot`, `\\sqrt`, `\\top`) with no leading/trailing spaces inside `$...$`.
- Do NOT fabricate authors, benchmarks, or results that are not in the Google Doc or verified arXiv metadata. Leave optional fields empty if unknown.
- `key` must be lowercase words joined by single hyphens (a-z, 0-9, '-'), short and descriptive, and must not collide with any existing key.
- `slug` should be a concise, clean Notion Sites custom URL slug (lowercase letters, digits, hyphens; no `/`, <= 60 chars) that does not collide with existing slugs or Notion reserved pathnames (such as `projects`, `about`, `blog`, `docs`).
- `title` must not collide with any existing title.
- `date` must be `YYYY`, `YYYY-MM`, or `YYYY-MM-DD` (or empty string if unknown).
- `url` and `code` must be `https://` URLs (or empty string if unknown).
- Writing & style rules (enforced by validation):
  - Use Title Case on all `##` and `###` headings and Markdown table column headers (keep minor words like `of`, `in`, `at`, `the`, `to`, `for`, `and` lowercase unless first/last; preserve acronyms and technical terms like `KV`, `GPU`, `vLLM`, `ACID`, `` `_delta_log` ``).
  - End any heading starting with `What`, `What's`, `Why`, `How`, `Where`, `When`, `Who`, or `Which` with `?`.
  - Always use the Oxford (serial) comma in lists of three or more items (`a, b, and c`) across prose, tables, captions, headings, and titles.
  - Avoid split-word bolding, spaces inside `**bold**` markers, double spaces, and trailing whitespace.
"""


class GeminiResearchAgent:
    """Calls Google Gemini's generateContent REST API with structured JSON output."""

    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_GEMINI_MODEL,
        *,
        client: httpx.Client | None = None,
        max_retries: int = 2,
        fallback_models: tuple[str, ...] = FALLBACK_GEMINI_MODELS,
    ):
        self._api_key = api_key
        self.model = model
        self._max_retries = max_retries
        self._fallback_models = tuple(fallback_models)
        timeout = httpx.Timeout(connect=15.0, read=180.0, write=30.0, pool=15.0)
        self._client = client or httpx.Client(timeout=timeout)
        self._owns_client = client is None

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def _candidate_models(self) -> list[str]:
        models = [self.model]
        for fallback in self._fallback_models:
            if fallback not in models:
                models.append(fallback)
        return models

    def _post_for_model(self, model: str, payload: dict[str, Any]) -> tuple[httpx.Response | None, str | None]:
        url = f"{GEMINI_API_BASE}/models/{model}:generateContent"
        headers = {"x-goog-api-key": self._api_key, "Content-Type": "application/json"}
        attempt = 0
        while True:
            try:
                resp = self._client.post(url, headers=headers, json=payload)
            except httpx.HTTPError as exc:
                if attempt >= self._max_retries:
                    return None, f"Gemini request failed for '{model}' ({type(exc).__name__}): {exc}"
                delay = GEMINI_RETRY_DELAYS[min(attempt, len(GEMINI_RETRY_DELAYS) - 1)]
                time.sleep(delay)
                attempt += 1
                continue
            if resp.status_code in GEMINI_RETRY_STATUSES and attempt < self._max_retries:
                delay = GEMINI_RETRY_DELAYS[min(attempt, len(GEMINI_RETRY_DELAYS) - 1)]
                time.sleep(delay)
                attempt += 1
                continue
            if resp.status_code in GEMINI_FALLBACK_STATUSES:
                return None, f"Gemini API error {resp.status_code} for '{model}': {resp.text[:300]}"
            if resp.status_code >= 400:
                raise ResearchAgentError(f"Gemini API error {resp.status_code}: {resp.text[:300]}")
            return resp, None

    def _post_with_fallback(self, payload: dict[str, Any]) -> httpx.Response:
        candidates = self._candidate_models()
        last_error = "Gemini request failed"
        for i, model in enumerate(candidates):
            resp, err = self._post_for_model(model, payload)
            if resp is not None:
                return resp
            last_error = err or last_error
            if i + 1 < len(candidates):
                print(
                    f"Gemini model '{model}' unavailable ({last_error}); falling back to '{candidates[i + 1]}'",
                    file=sys.stderr,
                )
        raise ResearchAgentError(last_error)

    def draft_paper(
        self,
        *,
        doc: DriveDoc,
        doc_markdown: str,
        existing_keys: set[str],
        existing_titles: set[str],
        existing_slugs: set[str] | None = None,
        arxiv_meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        parts = [
            f"Google Doc title: {doc.name}",
            f"Existing keys (do not reuse): {', '.join(sorted(existing_keys)) or '(none)'}",
            f"Existing titles (do not reuse): {', '.join(sorted(existing_titles)) or '(none)'}",
        ]
        if existing_slugs:
            parts.append(f"Existing site URL slugs (do not reuse): {', '.join(sorted(existing_slugs))}")
        if arxiv_meta:
            parts.append("Verified arXiv metadata:\n" + json.dumps(arxiv_meta, indent=2))
        parts.append("User's Google Doc notes:\n---\n" + clean_exported_markdown(doc_markdown) + "\n---")

        payload = {
            "systemInstruction": {"parts": [{"text": _SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": [{"text": "\n\n".join(parts)}]}],
            "generationConfig": {
                "temperature": 0.2,
                "responseMimeType": "application/json",
                "responseSchema": _RESPONSE_SCHEMA,
            },
        }
        resp = self._post_with_fallback(payload)
        data = resp.json()
        try:
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            parsed = json.loads(text)
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise ResearchAgentError(f"Gemini returned an unexpected response shape: {exc}") from exc
        if not isinstance(parsed, dict):
            raise ResearchAgentError("Gemini response JSON must be an object")
        return parsed


# ------------------------------------------------ normalization & rendering
def _slugify(text: str) -> str:
    slug = _NON_SLUG_RE.sub("-", text.lower()).strip("-")[:80].strip("-")
    return slug or "research-paper"


def _unique_slug(candidate: str, existing: set[str]) -> str:
    base = _slugify(candidate)
    if base not in existing:
        return base
    i = 2
    while f"{base[:75]}-{i}" in existing:
        i += 1
    return f"{base[:75]}-{i}"


def _unique_title(candidate: str, existing: set[str]) -> str:
    title = " ".join(candidate.split()).strip()
    if title not in existing:
        return title
    i = 2
    while f"{title} ({i})" in existing:
        i += 1
    return f"{title} ({i})"


def _valid_date(raw: Any) -> str | None:
    if not raw:
        return None
    text = str(raw).strip()
    if PARTIAL_DATE_RE.match(text):
        return text
    try:
        return _dt.date.fromisoformat(text).isoformat()
    except ValueError:
        return None


def _valid_https(raw: Any) -> str | None:
    if not raw:
        return None
    text = str(raw).strip()
    return text if text.startswith("https://") and not any(ch.isspace() for ch in text) else None


def _clean_summary(raw: Any) -> str | None:
    if not raw:
        return None
    text = " ".join(str(raw).split()).strip()
    if not text:
        return None
    if len(text) <= 300:
        return text
    return text[:297].rsplit(" ", 1)[0].rstrip(".,;:") + "..."


def _dedup_strings(raw: Any) -> list[str]:
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        return []
    seen: set[str] = set()
    out: list[str] = []
    for item in raw:
        text = " ".join(str(item).split()).strip()
        if text and text not in seen:
            seen.add(text)
            out.append(text)
    return out


def render_research_file(frontmatter: dict[str, Any], body: str) -> str:
    fm = yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True).rstrip("\n")
    body = body.strip()
    if body:
        return f"---\n{fm}\n---\n{body}\n"
    return f"---\n{fm}\n---\n"


def normalize_draft(
    draft: dict[str, Any],
    *,
    doc: DriveDoc,
    doc_markdown: str,
    existing_keys: set[str],
    existing_titles: set[str],
    arxiv_meta: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], str]:
    raw_title = str(draft.get("title") or (arxiv_meta or {}).get("title") or doc.name).strip()
    title = _unique_title(raw_title or doc.name, existing_titles)
    raw_key = str(draft.get("key") or title)
    key = _unique_slug(raw_key if SLUG_RE.match(raw_key) else raw_key, existing_keys)

    icon = str(draft.get("icon") or "").strip()[:16] or "📄"
    authors = _dedup_strings(draft.get("authors")) or list((arxiv_meta or {}).get("authors") or [])
    date = _valid_date(draft.get("date")) or _valid_date((arxiv_meta or {}).get("date"))
    summary = _clean_summary(draft.get("summary"))

    url = _valid_https(draft.get("url")) or _valid_https((arxiv_meta or {}).get("url"))
    if not url:
        match = _HTTPS_URL_RE.search(doc_markdown)
        if match:
            url = match.group(0).rstrip(".,;:")
    code = _valid_https(draft.get("code"))
    topics = _dedup_strings(draft.get("topics"))

    frontmatter: dict[str, Any] = {"key": key, "title": title, "icon": icon}
    if authors:
        frontmatter["authors"] = authors
    if date:
        frontmatter["date"] = date
    if summary:
        frontmatter["summary"] = summary
    if url:
        frontmatter["url"] = url
    if code:
        frontmatter["code"] = code
    if topics:
        frontmatter["topics"] = topics

    body = str(draft.get("body") or doc_markdown).strip()
    return frontmatter, body


# ------------------------------------------------------------------ ledger
def load_ledger(root: Path) -> dict[str, dict[str, Any]]:
    path = root / INGESTED_LEDGER
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ResearchAgentError(f"{INGESTED_LEDGER}: invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ResearchAgentError(f"{INGESTED_LEDGER}: expected a JSON object")
    return data


def save_ledger(root: Path, ledger: dict[str, dict[str, Any]]) -> None:
    path = root / INGESTED_LEDGER
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(ledger, indent=2, sort_keys=True) + "\n", encoding="utf-8")


# ------------------------------------------------------------- orchestrator
def ingest_research(
    *,
    root: Path,
    drive: GoogleDriveClient,
    agent: GeminiResearchAgent,
    allowed: dict[str, list[str]],
    folder_id: str | None = None,
    doc_id: str | None = None,
    skip_ids: set[str] | None = None,
    dry_run: bool = False,
    fetch_arxiv: bool = True,
    http_client: httpx.Client | None = None,
) -> list[IngestedItem]:
    """Find new Google Docs, format each via Gemini, validate, and write content/research/<key>.md."""
    content, load_errors = load_content(root)
    if load_errors:
        raise ResearchAgentError("existing content/ has validation errors:\n  " + "\n  ".join(load_errors))

    existing_keys = set(content.research)
    existing_titles = {p.title for p in content.research.values()}
    site_cfg_path = root / DEFAULT_SITE_CONFIG_PATH
    site_cfg = load_site_config(root) if site_cfg_path.is_file() else None
    existing_slugs = {p.slug for p in site_cfg.pages if p.slug} if site_cfg else set()
    ledger = load_ledger(root)
    skip = set(skip_ids or ())

    if doc_id:
        docs = [drive.get_doc(doc_id)]
    else:
        if not folder_id:
            raise ResearchAgentError("set --folder-id or GOOGLE_DRIVE_FOLDER_ID")
        docs = [d for d in drive.list_docs(folder_id) if d.id not in ledger and d.id not in skip]

    ingested: list[IngestedItem] = []
    now = _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")

    for doc in docs:
        doc_md = drive.export_markdown(doc.id)
        if not doc_md.strip():
            print(f"Skipping empty Google Doc '{doc.name}' ({doc.id})", file=sys.stderr)
            continue
        arxiv_meta = fetch_arxiv_metadata(doc_md, client=http_client) if fetch_arxiv else None
        draft = agent.draft_paper(
            doc=doc,
            doc_markdown=doc_md,
            existing_keys=existing_keys,
            existing_titles=existing_titles,
            existing_slugs=existing_slugs | set(NOTION_RESERVED_SLUGS),
            arxiv_meta=arxiv_meta,
        )
        frontmatter, body = normalize_draft(
            draft,
            doc=doc,
            doc_markdown=doc_md,
            existing_keys=existing_keys,
            existing_titles=existing_titles,
            arxiv_meta=arxiv_meta,
        )
        key = frontmatter["key"]
        source = f"{RESEARCH_DIR}/{key}.md"
        rendered = render_research_file(frontmatter, body)

        try:
            paper = parse_research(rendered, source)
        except ContentError as exc:
            raise ResearchAgentError(f"generated paper for '{doc.name}' failed parsing: {exc}") from exc
        content.research[paper.key] = paper
        val_errors = validate(content, allowed)
        if val_errors:
            raise ResearchAgentError(
                f"generated paper for '{doc.name}' failed validation:\n  " + "\n  ".join(val_errors)
            )

        raw_slug = str(draft.get("slug") or paper.key).strip()
        suggested_slug = suggest_unique_slug(raw_slug, existing_slugs)
        suggested_url = (
            f"{site_cfg.base_url.rstrip('/')}/{suggested_slug}" if site_cfg else None
        )

        existing_keys.add(paper.key)
        existing_titles.add(paper.title)
        existing_slugs.add(suggested_slug)

        if not dry_run:
            target_path = root / source
            target_path.parent.mkdir(parents=True, exist_ok=True)
            target_path.write_text(rendered, encoding="utf-8")
            if site_cfg is not None:
                suggested_url = register_research_page(
                    root,
                    title=paper.title,
                    slug=suggested_slug,
                    research_key=paper.key,
                )
            ledger[doc.id] = {
                "key": paper.key,
                "title": paper.title,
                "doc_name": doc.name,
                "doc_url": doc.web_view_link,
                "ingested_at": now,
            }

        ingested.append(
            IngestedItem(
                doc_id=doc.id,
                doc_name=doc.name,
                doc_url=doc.web_view_link,
                key=paper.key,
                title=paper.title,
                source=source,
                paper_url=paper.url,
                suggested_slug=suggested_slug,
                suggested_url=suggested_url,
            )
        )

    if not dry_run and ingested:
        save_ledger(root, ledger)

    return ingested
