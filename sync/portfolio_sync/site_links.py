"""Live custom-domain link and Notion Sites slug verification (`config/site.yaml`)."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import yaml

from .config import ConfigError, normalize_id
from .content import Content

DEFAULT_SITE_CONFIG_PATH = "config/site.yaml"
MAX_SLUG_LENGTH = 60
_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_NON_SLUG_RE = re.compile(r"[^a-z0-9]+")
_REDIRECT_META_RE = re.compile(r'\["requiredRedirectMetadata"\s*,\s*(\{[^<]*?\}|null)\]')
_REDIRECT_CODES = {301, 302, 307, 308}

# Top-level pathnames reserved by Notion Sites (cannot be used as custom page slugs).
NOTION_RESERVED_SLUGS = frozenset({
    "about",
    "api",
    "api-beta",
    "blog",
    "careers",
    "confluence",
    "customers",
    "desktop",
    "docs",
    "educators",
    "enterprise",
    "evernote",
    "guides",
    "help",
    "login",
    "logout",
    "mobile",
    "notes",
    "personal",
    "pricing",
    "product",
    "projects",
    "remote",
    "signup",
    "sitemap",
    "startups",
    "students",
    "teams",
    "templates",
    "web-clipper",
    "wikis",
})


@dataclass(frozen=True)
class RedirectRule:
    source: str
    target: str


@dataclass(frozen=True)
class SitePage:
    name: str
    slug: str
    page_id: str | None = None
    research_key: str | None = None

    def url(self, base_url: str) -> str:
        base = base_url.rstrip("/")
        return f"{base}/{self.slug}" if self.slug else f"{base}/"


@dataclass(frozen=True)
class ExternalLink:
    name: str
    url: str


@dataclass(frozen=True)
class SiteConfig:
    base_url: str
    redirects: tuple[RedirectRule, ...] = ()
    pages: tuple[SitePage, ...] = ()
    external_links: tuple[ExternalLink, ...] = ()
    source: str = DEFAULT_SITE_CONFIG_PATH


@dataclass(frozen=True)
class LinkCheckResult:
    kind: str  # "redirect" | "page" | "external"
    name: str
    url: str
    ok: bool
    detail: str


def _parse_raw_site_yaml(config_path: Path) -> dict[str, Any]:
    if not config_path.is_file():
        raise ConfigError(f"site config not found: {config_path}")
    try:
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"{config_path}: invalid YAML: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"{config_path}: expected a YAML mapping at the top level")
    return raw


def load_site_config(root: Path, path: str = DEFAULT_SITE_CONFIG_PATH) -> SiteConfig:
    config_path = Path(path) if Path(path).is_absolute() else (root / path)
    raw = _parse_raw_site_yaml(config_path)

    base_url = str(raw.get("base_url") or "").strip().rstrip("/")
    redirects: list[RedirectRule] = []
    for item in raw.get("redirects") or []:
        if not isinstance(item, dict):
            raise ConfigError(f"{path}: each redirect entry must be a mapping")
        redirects.append(
            RedirectRule(
                source=str(item.get("from") or "").strip(),
                target=str(item.get("to") or "").strip(),
            )
        )

    pages: list[SitePage] = []
    for item in raw.get("pages") or []:
        if not isinstance(item, dict):
            raise ConfigError(f"{path}: each page entry must be a mapping")
        raw_slug = item.get("slug")
        slug = "" if raw_slug is None else str(raw_slug).strip()
        raw_id = item.get("page_id")
        page_id = normalize_id(raw_id) if raw_id else None
        raw_rk = item.get("research_key")
        research_key = str(raw_rk).strip() if raw_rk else None
        pages.append(
            SitePage(
                name=str(item.get("name") or "").strip(),
                slug=slug,
                page_id=page_id,
                research_key=research_key,
            )
        )

    external_links: list[ExternalLink] = []
    for item in raw.get("external_links") or []:
        if not isinstance(item, dict):
            raise ConfigError(f"{path}: each external_links entry must be a mapping")
        external_links.append(
            ExternalLink(
                name=str(item.get("name") or "").strip(),
                url=str(item.get("url") or "").strip(),
            )
        )

    return SiteConfig(
        base_url=base_url,
        redirects=tuple(redirects),
        pages=tuple(pages),
        external_links=tuple(external_links),
        source=path,
    )


def validate_site_config(config: SiteConfig, content: Content | None = None) -> list[str]:
    errors: list[str] = []
    src = config.source
    if not config.base_url.startswith("https://") or any(ch.isspace() for ch in config.base_url):
        errors.append(f"{src}: base_url must be an https:// URL without spaces")

    for i, r in enumerate(config.redirects, start=1):
        if not r.source.startswith(("http://", "https://")):
            errors.append(f"{src}: redirect #{i} 'from' must be an http(s):// URL")
        if not r.target.startswith("https://"):
            errors.append(f"{src}: redirect #{i} 'to' must be an https:// URL")

    seen_slugs: dict[str, str] = {}
    seen_research_keys: set[str] = set()
    for i, p in enumerate(config.pages, start=1):
        label = p.name or f"page #{i}"
        if not p.name:
            errors.append(f"{src}: page #{i} is missing 'name'")
        if p.slug != "":
            if "/" in p.slug:
                errors.append(f"{src}: '{label}' slug '{p.slug}' cannot contain '/' (Notion slugs must be flat)")
            elif len(p.slug) > MAX_SLUG_LENGTH:
                errors.append(f"{src}: '{label}' slug '{p.slug}' exceeds {MAX_SLUG_LENGTH} characters")
            elif not _SLUG_RE.match(p.slug):
                errors.append(
                    f"{src}: '{label}' slug '{p.slug}' must be lowercase letters, numbers, and hyphens"
                )
            elif p.slug in NOTION_RESERVED_SLUGS:
                errors.append(f"{src}: '{label}' slug '{p.slug}' is a reserved pathname on Notion")
        if p.slug in seen_slugs:
            errors.append(f"{src}: duplicate slug '{p.slug}' used by '{seen_slugs[p.slug]}' and '{label}'")
        else:
            seen_slugs[p.slug] = label
        if p.page_id is not None and not _ID_RE.match(p.page_id):
            errors.append(f"{src}: '{label}' page_id '{p.page_id}' is not a valid 32-hex Notion ID")
        if p.research_key:
            seen_research_keys.add(p.research_key)
            if content is not None and p.research_key not in content.research:
                errors.append(
                    f"{src}: '{label}' references unknown research_key '{p.research_key}'"
                )

    for i, link in enumerate(config.external_links, start=1):
        label = link.name or f"external_links #{i}"
        if not link.name:
            errors.append(f"{src}: external_links #{i} is missing 'name'")
        if not link.url.startswith("https://") or any(ch.isspace() for ch in link.url):
            errors.append(f"{src}: '{label}' url must be an https:// URL")

    return errors


def suggest_unique_slug(candidate: str, existing_slugs: set[str] | frozenset[str] = frozenset()) -> str:
    """Turn a title or key into a valid, non-reserved, unique Notion Sites slug."""
    base = _NON_SLUG_RE.sub("-", candidate.lower()).strip("-")[:MAX_SLUG_LENGTH].strip("-")
    if not base:
        base = "paper-review"
    if base in NOTION_RESERVED_SLUGS:
        base = f"paper-{base}"[:MAX_SLUG_LENGTH].strip("-")
    if base not in existing_slugs and base not in NOTION_RESERVED_SLUGS:
        return base
    i = 2
    while True:
        suffix = f"-{i}"
        slug = f"{base[:MAX_SLUG_LENGTH - len(suffix)].rstrip('-')}{suffix}"
        if slug not in existing_slugs and slug not in NOTION_RESERVED_SLUGS:
            return slug
        i += 1


def register_research_page(
    root: Path,
    *,
    title: str,
    slug: str,
    research_key: str,
    path: str = DEFAULT_SITE_CONFIG_PATH,
) -> str | None:
    """Append a newly ingested research paper slug to config/site.yaml if not already listed.

    Returns the full suggested URL (e.g. 'https://www.fayedraza.dev/<slug>'), or None if
    config/site.yaml does not exist in `root`.
    """
    config_path = Path(path) if Path(path).is_absolute() else (root / path)
    if not config_path.is_file():
        return None
    config = load_site_config(root, path)
    for existing in config.pages:
        if existing.research_key == research_key:
            return existing.url(config.base_url)

    entry = {"name": title, "slug": slug, "research_key": research_key}
    raw_text = config_path.read_text(encoding="utf-8")
    entry_yaml = yaml.safe_dump([entry], sort_keys=False, allow_unicode=True).rstrip("\n")
    indented = "\n".join(f"  {line}" for line in entry_yaml.splitlines())

    # Insert cleanly right before `external_links:` if present, else append at EOF.
    marker = "\nexternal_links:"
    if marker in raw_text:
        head, tail = raw_text.split(marker, 1)
        updated = f"{head.rstrip()}\n{indented}\n{marker}{tail}"
    else:
        updated = f"{raw_text.rstrip()}\n{indented}\n"
    config_path.write_text(updated, encoding="utf-8")
    return f"{config.base_url.rstrip('/')}/{slug}"


def extract_notion_page_id(html: str) -> str | None:
    """Extract the resolved Notion pageId from Notion Sites' server-rendered HTML."""
    match = _REDIRECT_META_RE.search(html)
    if not match:
        return None
    payload = json.loads(match.group(1))
    if not isinstance(payload, dict):
        return None
    page_id = payload.get("pageId")
    return normalize_id(page_id) if page_id else None


def _same_url(actual: str, expected: str) -> bool:
    return actual.strip().rstrip("/") == expected.strip().rstrip("/")


def verify_site_links(
    config: SiteConfig,
    *,
    client: httpx.Client | None = None,
    timeout: float = 15.0,
) -> list[LinkCheckResult]:
    """Verify all redirects, Notion custom page slugs, and external links against live HTTP."""
    owns = client is None
    http = client or httpx.Client(
        timeout=timeout,
        headers={"User-Agent": "portfolio-sync-verify-links/1.0"},
    )
    results: list[LinkCheckResult] = []
    try:
        for rule in config.redirects:
            try:
                resp = http.get(rule.source, follow_redirects=False)
                loc = resp.headers.get("location", "")
                if resp.status_code in _REDIRECT_CODES and _same_url(loc, rule.target):
                    results.append(
                        LinkCheckResult("redirect", f"{rule.source} → {rule.target}", rule.source, True,
                                        f"HTTP {resp.status_code} → {loc}")
                    )
                else:
                    results.append(
                        LinkCheckResult(
                            "redirect",
                            f"{rule.source} → {rule.target}",
                            rule.source,
                            False,
                            f"expected 301/302 → {rule.target}, got HTTP {resp.status_code} (location={loc!r})",
                        )
                    )
            except httpx.HTTPError as exc:
                results.append(
                    LinkCheckResult("redirect", f"{rule.source} → {rule.target}", rule.source, False,
                                    f"{type(exc).__name__}: {exc}")
                )

        for page in config.pages:
            url = page.url(config.base_url)
            try:
                resp = http.get(url, follow_redirects=True)
                if resp.status_code != 200:
                    results.append(
                        LinkCheckResult("page", page.name, url, False, f"HTTP {resp.status_code}")
                    )
                    continue
                resolved = extract_notion_page_id(resp.text)
                if not resolved:
                    results.append(
                        LinkCheckResult(
                            "page",
                            page.name,
                            url,
                            False,
                            "slug did not resolve to any Notion page (set custom slug in Share → Publish)",
                        )
                    )
                elif page.page_id and resolved != page.page_id:
                    results.append(
                        LinkCheckResult(
                            "page",
                            page.name,
                            url,
                            False,
                            f"resolved to wrong pageId {resolved} (expected {page.page_id})",
                        )
                    )
                else:
                    suffix = f"pageId {resolved}" if page.page_id else f"pageId {resolved} (unpinned)"
                    results.append(LinkCheckResult("page", page.name, url, True, f"HTTP 200 · {suffix}"))
            except httpx.HTTPError as exc:
                results.append(
                    LinkCheckResult("page", page.name, url, False, f"{type(exc).__name__}: {exc}")
                )

        for link in config.external_links:
            try:
                resp = http.get(link.url, follow_redirects=True)
                if resp.status_code == 200:
                    results.append(LinkCheckResult("external", link.name, link.url, True, "HTTP 200"))
                else:
                    results.append(
                        LinkCheckResult("external", link.name, link.url, False, f"HTTP {resp.status_code}")
                    )
            except httpx.HTTPError as exc:
                results.append(
                    LinkCheckResult("external", link.name, link.url, False, f"{type(exc).__name__}: {exc}")
                )
    finally:
        if owns:
            http.close()

    return results


def format_verification_markdown(config: SiteConfig, results: list[LinkCheckResult]) -> str:
    passed = sum(1 for r in results if r.ok)
    total = len(results)
    status = "PASS" if passed == total else "FAIL"
    lines = [
        f"## Live link verification — {config.base_url} ({status}: {passed}/{total})",
        "",
        "| Status | Type | Page / Link | URL | Details |",
        "|---|---|---|---|---|",
    ]
    for r in results:
        icon = "✅" if r.ok else "❌"
        lines.append(f"| {icon} | {r.kind} | {r.name} | {r.url} | {r.detail} |")
    return "\n".join(lines) + "\n"
