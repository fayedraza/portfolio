"""Command-line entry point: validate, plan (dry run), sync and status."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import gitops, state
from .changes import diff_changeset, full_changeset, offline_changes
from .config import ConfigError, Settings, load_settings
from .content import load_content, validate
from .report import Report
from .research_agent import (
    DEFAULT_GEMINI_MODEL,
    GeminiResearchAgent,
    GoogleDriveClient,
    ResearchAgentError,
    ingest_research,
    service_account_token,
)
from .site_links import (
    DEFAULT_SITE_CONFIG_PATH,
    format_verification_markdown,
    load_site_config,
    validate_site_config,
    verify_site_links,
)

WATCHED = ["content", "config"]


def _short(sha: str | None) -> str:
    return sha[:7] if sha else "none"


def _load_valid_content(root: Path, settings: Settings):
    content, errors = load_content(root)
    errors += validate(content, settings.allowed)
    return content, errors


def cmd_validate(args: argparse.Namespace) -> int:
    root = Path(args.repo).resolve()
    settings = load_settings(root)
    content, errors = _load_valid_content(root, settings)
    site_path = root / DEFAULT_SITE_CONFIG_PATH
    if site_path.is_file():
        site_cfg = load_site_config(root)
        errors += validate_site_config(site_cfg, content)
    if errors:
        print("Validation failed:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    print(
        f"OK: about={'yes' if content.about else 'missing'}, "
        f"{len(content.projects)} project(s), {len(content.research)} research paper(s), "
        f"{len(content.career)} career entr(y/ies)."
    )
    return 0


def cmd_verify_links(args: argparse.Namespace) -> int:
    root = Path(args.repo).resolve()
    site_cfg = load_site_config(root, args.config)
    cfg_errors = validate_site_config(site_cfg)
    if cfg_errors:
        print("Site config validation failed:", file=sys.stderr)
        for err in cfg_errors:
            print(f"  - {err}", file=sys.stderr)
        return 1
    results = verify_site_links(site_cfg, timeout=args.timeout)
    markdown = format_verification_markdown(site_cfg, results)
    print(markdown)
    if args.summary:
        with open(args.summary, "a", encoding="utf-8") as handle:
            handle.write(markdown + "\n")
    return 0 if all(r.ok for r in results) else 1


def _resolve_since(root: Path, settings: Settings, target: str, explicit: str | None):
    if explicit:
        sha = gitops.resolve(root, explicit)
        if not sha:
            raise gitops.GitError(f"--since {explicit} is not a known commit")
        return sha, f"--since {explicit}"
    tag = gitops.tag_name(target)
    sha = gitops.resolve(root, tag)
    if sha:
        return sha, f"tag {tag}"
    recorded = state.get_commit(settings.state_path, target)
    if recorded:
        sha = gitops.resolve(root, recorded)
        if sha:
            return sha, "state file"
    return None, None


def cmd_sync(args: argparse.Namespace) -> int:
    root = Path(args.repo).resolve()
    settings = load_settings(root)
    target_name = args.target or os.environ.get("NOTION_SYNC_TARGET")
    if not target_name:
        raise ConfigError("choose a target with --target or NOTION_SYNC_TARGET")
    target = settings.target(target_name)
    dry_run = args.command == "plan" or args.dry_run

    content, errors = _load_valid_content(root, settings)
    if errors:
        print("Validation failed, nothing was sent to Notion:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    head = gitops.head(root)
    dirty = gitops.dirty_paths(root, WATCHED)
    if dirty and not dry_run and not args.allow_dirty:
        print(
            "error: uncommitted changes under content/ or config/:\n  "
            + "\n  ".join(dirty)
            + "\nCommit them, or pass --allow-dirty.",
            file=sys.stderr,
        )
        return 2
    # From here on, a dirty tree means a dry run or an explicit preview (--allow-dirty):
    # compare against the working tree, and never move markers.
    worktree = bool(dirty)
    if worktree and not dry_run and (args.update_tag or args.push_tag):
        print("error: markers can't move for uncommitted content; drop --update-tag/--push-tag.", file=sys.stderr)
        return 2

    since, since_source = (None, None) if args.full else _resolve_since(
        root, settings, target_name, args.since
    )
    report = Report(
        target_name=target_name,
        page_url=target.home_url,
        commit=head,
        since=since,
        since_source=since_source,
        full=True,
        dry_run=dry_run,
    )

    if args.full:
        cs = full_changeset(content)
    elif since is None:
        cs = full_changeset(content)
        cs.notes.append(
            f"No marker found for '{target_name}': treating every entity as changed (full reconcile)."
        )
    else:
        if not worktree and gitops.is_ancestor(root, head, since):
            report.full = False
            report.warnings.append(
                f"'{target_name}' already includes {_short(head)} ({since_source} is at {_short(since)}). Nothing to do."
            )
            _emit(report, args.summary)
            return 0
        diff = gitops.changed_files(root, since, None if worktree else head, WATCHED)
        cs = diff_changeset(content, diff, lambda path: gitops.show_file(root, since, path))
    report.full = cs.full
    report.warnings.extend(cs.notes)
    if worktree:
        report.warnings.append(
            "Includes uncommitted changes under content/ or config/; sync markers are not moved for this run."
        )

    if cs.is_empty():
        report.warnings.append("No Notion-relevant changes in this range.")
    elif not settings.token:
        if not dry_run:
            print("error: NOTION_TOKEN is not set.", file=sys.stderr)
            return 2
        report.changes.extend(offline_changes(cs))
        report.warnings.append(
            "NOTION_TOKEN is not set: listing planned entities only, without comparing to Notion."
        )
    else:
        from .notion_api import Notion
        from .syncer import Syncer, load_writeup_hook

        hook, hook_warning = (None, None) if args.skip_writeups else load_writeup_hook()
        if hook_warning:
            report.warnings.append(hook_warning)
        notion = Notion(settings.token, settings.notion_api_version)
        Syncer(
            notion, settings, target, content, dry_run=dry_run, writeup_hook=hook,
            allow_mass_archive=args.allow_mass_archive,
        ).run(cs, report)

    _emit(report, args.summary)
    if report.errors:
        return 1
    if not dry_run and not worktree:
        state.record_sync(settings.state_path, target_name, head, full=cs.full)
        if args.update_tag or args.push_tag:
            tag = gitops.tag_name(target_name)
            gitops.move_tag(root, tag, head)
            if args.push_tag:
                gitops.push_tag(root, tag, remote=args.remote)
            print(f"Marker {tag} -> {_short(head)}")
    return 0


def _emit(report: Report, summary_path: str | None) -> None:
    text = report.to_markdown()
    print(text)
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as handle:
            handle.write(text + "\n")


def cmd_status(args: argparse.Namespace) -> int:
    root = Path(args.repo).resolve()
    settings = load_settings(root)
    head = gitops.head(root)
    names = [args.target] if args.target else sorted(settings.targets)
    print(f"HEAD {_short(head)}")
    for name in names:
        tag = gitops.tag_name(name)
        tag_sha = gitops.resolve(root, tag)
        recorded = state.get_commit(settings.state_path, name)
        up_to_date = bool(tag_sha) and gitops.is_ancestor(root, head, tag_sha)
        print(
            f"{name}: tag {tag}={_short(tag_sha)}, state file={_short(recorded)}, "
            f"{'up to date' if up_to_date else 'behind HEAD (or never synced)'}"
        )
    return 0


def cmd_ingest_research(args: argparse.Namespace) -> int:
    root = Path(args.repo).resolve()
    settings = load_settings(root)
    folder_id = args.folder_id or os.environ.get("GOOGLE_DRIVE_FOLDER_ID") or None
    doc_id = args.doc_id or None
    if not doc_id and not folder_id:
        raise ConfigError("set --folder-id or GOOGLE_DRIVE_FOLDER_ID (or pass --doc-id)")

    api_key = os.environ.get("GEMINI_API_KEY") or ""
    if not api_key:
        raise ConfigError("GEMINI_API_KEY is not set")

    access_token = os.environ.get("GOOGLE_DRIVE_ACCESS_TOKEN") or ""
    if not access_token:
        sa_json = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON") or ""
        if not sa_json:
            raise ConfigError("GOOGLE_SERVICE_ACCOUNT_JSON is not set")
        access_token = service_account_token(sa_json)

    model = args.model or os.environ.get("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL
    skip_ids = {s.strip() for s in (args.skip_ids or "").split(",") if s.strip()}

    drive = GoogleDriveClient(access_token)
    agent = GeminiResearchAgent(api_key, model=model)
    try:
        items = ingest_research(
            root=root,
            drive=drive,
            agent=agent,
            allowed=settings.allowed,
            folder_id=folder_id,
            doc_id=doc_id,
            skip_ids=skip_ids,
            dry_run=args.dry_run,
            fetch_arxiv=not args.no_arxiv,
        )
    finally:
        drive.close()
        agent.close()

    if args.output_json:
        Path(args.output_json).write_text(
            json.dumps([item.to_dict() for item in items], indent=2) + "\n",
            encoding="utf-8",
        )

    if not items:
        print("No new research Google Docs found.")
        return 0
    verb = "Would ingest" if args.dry_run else "Ingested"
    print(f"{verb} {len(items)} research paper(s):")
    for item in items:
        print(f"  - {item.title} -> {item.source} (doc: {item.doc_name})")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="portfolio-sync",
        description="Sync the Notion portfolio from content/ in this repo.",
    )
    parser.add_argument("--repo", default=".", help="repo root (default: current directory)")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("validate", help="check content/ against config/notion.yaml; no Notion calls")

    status = sub.add_parser("status", help="show sync markers per target")
    status.add_argument("--target")

    for name, helptext in (
        ("sync", "write changed entities to a Notion target"),
        ("plan", "dry run: show what sync would change, without writing"),
    ):
        p = sub.add_parser(name, help=helptext)
        p.add_argument("--target", help="staging or production (or NOTION_SYNC_TARGET)")
        p.add_argument("--full", action="store_true", help="treat every entity as changed and archive orphans")
        p.add_argument("--since", help="diff from this ref instead of the target's marker")
        p.add_argument("--dry-run", action="store_true", help="read Notion and report, but write nothing")
        p.add_argument("--update-tag", action="store_true", help="move tag notion/<target> to HEAD after success")
        p.add_argument("--push-tag", action="store_true", help="also push the tag (implies --update-tag)")
        p.add_argument("--remote", default="origin")
        p.add_argument("--summary", help="append the Markdown report to this file (e.g. $GITHUB_STEP_SUMMARY)")
        p.add_argument("--skip-writeups", action="store_true", help="do not sync write-up page bodies")
        p.add_argument("--allow-dirty", action="store_true",
                       help="preview: include uncommitted content/config changes (markers are not moved)")
        p.add_argument("--allow-mass-archive", action="store_true",
                       help="allow archiving more than 3 rows, or every keyed row of a database")
    ingest = sub.add_parser(
        "ingest-research",
        help="read new Google Docs from Drive, draft content/research/<key>.md via Gemini, and validate",
    )
    ingest.add_argument("--folder-id", help="Google Drive folder ID (or GOOGLE_DRIVE_FOLDER_ID)")
    ingest.add_argument("--doc-id", help="ingest one specific Google Doc ID (ad-hoc)")
    ingest.add_argument("--model", help=f"Gemini model name (default: {DEFAULT_GEMINI_MODEL} or GEMINI_MODEL)")
    ingest.add_argument("--skip-ids", help="comma-separated Google Doc IDs to skip")
    ingest.add_argument("--dry-run", action="store_true", help="draft and validate without writing files")
    ingest.add_argument("--no-arxiv", action="store_true", help="skip arXiv metadata lookup")
    ingest.add_argument("--output-json", help="write ingested paper metadata as JSON to this path")

    verify = sub.add_parser(
        "verify-links",
        help="verify live custom-domain redirects, Notion page slugs, and external links from config/site.yaml",
    )
    verify.add_argument("--config", default=DEFAULT_SITE_CONFIG_PATH, help="path to site.yaml")
    verify.add_argument("--summary", help="append the Markdown report to this file (e.g. $GITHUB_STEP_SUMMARY)")
    verify.add_argument("--timeout", type=float, default=15.0, help="HTTP timeout per request in seconds")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    handlers = {
        "validate": cmd_validate,
        "status": cmd_status,
        "sync": cmd_sync,
        "plan": cmd_sync,
        "ingest-research": cmd_ingest_research,
        "verify-links": cmd_verify_links,
    }
    try:
        return handlers[args.command](args)
    except (ConfigError, ResearchAgentError, gitops.GitError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
