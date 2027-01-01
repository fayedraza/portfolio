# Portfolio content → Notion

This repo is the **ground truth** for my Notion portfolio page ("Hi, I'm Fayed 👋"):
the About me section, the "My projects" gallery with a write-up page for each
project, and the Career Timeline. I edit Markdown and YAML here, and Notion is
updated from it only when I ask.

```
content/  ──(PR + merge to main)──►  GitHub workflow ──► staging copy (private)
                                                     └─(Run workflow, with publish ticked)─► live page
        ▲
        └── /sync-notion in Claude Code: check, preview to staging, review drift
```

- **`portfolio-sync`** (in `sync/`) is the Python CLI that does the deterministic
  work. It validates `content/`, works out what changed since the last sync, and
  writes to Notion.
- **`notion-sync`** (source in `claude-setup/`) is a Claude Code subagent that I call
  with `/sync-notion`. It runs the CLI for me and reads Notion through the Notion MCP server to spot hand
  edits. It never writes to the live page itself.

**First time? Follow [docs/SETUP.md](docs/SETUP.md).** It's an ordered checklist:
integrations, export of the live page, the staging copy, GitHub environments,
the Claude Code agent, and turning on production.

---

## Sync Pipeline Diagram

The following diagram illustrates the complete step-by-step sync workflow from local authoring through validation, staging deployment, and production promotion:

```mermaid
flowchart TD
    subgraph Local ["Local Environment"]
        A[Edit Content: Markdown & YAML] --> B["portfolio-sync validate"]
        B --> C["portfolio-sync plan / sync --target staging"]
    end

    subgraph CI ["GitHub Actions Workflow (.github/workflows/notion-sync.yml)"]
        D["1. validate Job\n(Unit Tests + Schema Check)"] --> E["2. stage Job\n(Syncs to Private Staging Copy)"]
        E --> F["3. promote Job\n(Requires GitHub Environment Approval)"]
    end

    subgraph Notion ["Notion Workspace"]
        G[Private Staging Copy]
        H[Live Production Page]
    end

    Local -- "PR / Merge to main" --> CI
    E -.-> G
    F -.->|"User Approves PR/Deploy"| H

    style Local fill:#f9f,stroke:#333,stroke-width:2px
    style CI fill:#bbf,stroke:#333,stroke-width:2px
    style Notion fill:#bfb,stroke:#333,stroke-width:2px
```

---

## Contents

1. [Repo layout](#repo-layout)
2. [Editing content](#editing-content)
3. [Publishing a change](#publishing-a-change)
4. [Calling the agent](#calling-the-agent)
5. [Using the CLI directly](#using-the-cli-directly)
6. [How changes are detected](#how-changes-are-detected)
7. [Troubleshooting](#troubleshooting)

---

## Repo layout

| Path | What it is |
|---|---|
| `content/about.md` | About me: the heading, paragraphs and links line at the top of the home page |
| `content/projects/<key>.md` | One file per project. The frontmatter is the gallery row; the body is the write-up, shown when you open the card |
| `content/research/<key>.md` | One file per research paper. Synced as a child page inside the "Research Papers" page |
| `content/career.yaml` | Career Timeline rows |
| `templates/` | Copyable templates and authoring rules ([templates/README.md](templates/README.md)). Never synced |
| `schema/content.schema.json` | Structural description of the content files |
| `config/notion.yaml` | Notion page and data-source IDs for each target (`production`, `staging`), plus the allowed select options |
| `sync/portfolio_sync/` | The `portfolio-sync` CLI |
| `sync/bootstrap.py` | One-time, read-only export of the live page into content files ([setup step 4](docs/SETUP.md)) |
| `tests/` | Unit tests. Notion is stubbed, so no token is needed |
| `claude-setup/` | Source of the agent, the `/sync-notion` command, the project settings and the MCP config |
| `scripts/install-claude.sh` | Installs `claude-setup/` into `.claude/` and `.mcp.json` |
| `.github/workflows/notion-sync.yml` | validate → stage → **Promote to production** (only from **Run workflow** with `publish` ticked, and with `PRODUCTION_ENABLED`) |
| `.github/workflows/research-ingest.yml` | Weekly (and ad-hoc) Google Drive → Gemini agent that drafts `content/research/<key>.md` and opens a PR for review ([docs/RESEARCH_AGENT.md](docs/RESEARCH_AGENT.md)) |
| `.env.example` | Template for local settings. Copy it to `.env` (gitignored), which holds the **staging** token only |

---

## Editing content

Start from the templates. The full rules are in [templates/README.md](templates/README.md).

| To… | Do this |
|---|---|
| Change the About me text or links | Edit `content/about.md`. The body paragraphs, separated by blank lines, become Notion paragraphs. Lines that start with `- ` become bullets |
| Update the resume | Replace the PDF in `content/resume/`, keeping its name. The Resume link on the page opens it on GitHub, so merging to `main` updates it everywhere, including the live page. It includes my phone number on purpose |
| Add a project | Copy `templates/project.md` to `content/projects/<key>.md`, where `<key>` matches the `key:` field |
| Edit a project | Edit its frontmatter (gallery card) or its body (the write-up inside the card) |
| Edit the AI Agent Wrapper details page | Edit `content/projects/ai-agent/details.md` |
| Remove a project | Delete its file. After approval, the card, its write-up and any pages inside it are archived |
| Add or edit a research paper | Copy `templates/research.md` to `content/research/<key>.md`, where `<key>` matches `key:`. The "Research Papers" page is created automatically on first sync |
| Remove a research paper | Delete its file. Its child page under "Research Papers" is archived |
| Add or edit a career entry | Edit `content/career.yaml` (examples in `templates/career.yaml`) |
| Remove a career entry | Delete the entry. Its row is archived |
| Add a new language, topic, status or type | Add the option in Notion, **in both copies**, then to `allowed:` in `config/notion.yaml` |

Rules that matter:

- **Keys are identities.** `key` is how a file is matched to a Notion row. You can
  rename `name` freely. Changing `key` means "this is a different project", so the
  old row gets archived on a full reconcile.
- **Quote dates:** `start: "2026-01-01"`.
- **Select values must already exist** in `config/notion.yaml`. Otherwise
  validation fails before anything is sent to Notion.
- **Images:**
  - For a new image, commit it and use its `raw.githubusercontent.com` URL.
  - To keep an image that was already uploaded to Notion, put
    `<!-- notion:keep <block-id> -->` on its own line where the image belongs.
- **Pages inside a write-up** are synced from `content/projects/<key>/*.md` when the
  project has `manage_subpages: true`. One example is
  `content/projects/ai-agent/details.md`. Pages without a file stay hand-edited.
- **Never edit the formula columns** "Bar start" and "Bar end". The sync never writes them.
- **Edits made directly in Notion are overwritten** by the next sync of that entity.
  If you changed something in Notion and want to keep it, copy it into the repo first.
  `/sync-notion review` lists these edits.

Check your edits locally at any time. This needs no secrets and makes no Notion calls:

```bash
portfolio-sync validate
```

It checks the following:

- required fields;
- date format, and that `end` is not before `start`;
- key format and uniqueness;
- `https://` URLs;
- select values against `config/notion.yaml`;
- the shape of the about links.

---

## Publishing a change

1. Edit on a branch, run `portfolio-sync validate`, commit and open a PR.
2. Merge to `main`. GitHub allows it only once **Validate content** passes. The workflow then runs:
   - **validate**: the unit tests and the same content checks. No secrets needed.
   - **stage**: in the `notion-staging` environment, with the staging token. It syncs
     what changed since tag `notion/staging` to the private copy, then moves the tag.
     If the sync code (`sync/` or `pyproject.toml`) changed, it does a full reconcile.
     The job summary shows a table of every entity and what changed.
     - If staging isn't configured, the job skips with a notice and writes nothing.
     - The summary always ends with whether production will be promoted.
3. Look at the staging page.
4. When you're happy with it, publish: open [Notion sync](https://github.com/fayedraza/portfolio/actions/workflows/notion-sync.yml),
   choose **Run workflow** on `main`, tick **publish** and run it. It syncs staging
   again, then updates the live page and moves `notion/production`.
   - It also needs the repository variable `PRODUCTION_ENABLED` to be `true`.
   - It updates staging, then waits for my approval (**Review deployments** in the run)
     before it changes the live page.

**A merge never changes the live page.** Each publish includes everything on `main`
that isn't live yet.

A merge that only touches other files, such as docs or tests, doesn't start a run.

After changing `config/notion.yaml` or the sync code, tick `full` as well when you
publish, so that everything on the live page is checked.

---

## Calling the agent

Install it once with `scripts/install-claude.sh` ([setup step 9](docs/SETUP.md)).
Then open Claude Code in this repo and use `/sync-notion`. You can also just ask in
plain words, for example "sync my portfolio to staging" or "what's changed since the
last publish?"

| Command | What it does | Writes to Notion? |
|---|---|---|
| `/sync-notion` or `/sync-notion status` | Shows the markers and what is on `main` but not yet on staging or production. Also lists uncommitted or unpushed content changes | No |
| `/sync-notion check` | `validate`, then a dry-run plan against staging | No |
| `/sync-notion staging` | Validates, plans, then syncs **committed** content to the staging copy | Staging only |
| `/sync-notion staging --full` | Same, but reconciles everything, archiving rows whose key is gone | Staging only |
| `/sync-notion staging --preview` | Includes **uncommitted** edits, so you can see a draft on staging | Staging only |
| `/sync-notion production [--full]` | Shows what would be published and gives you the link to publish it yourself | No |
| `/sync-notion review [staging\|production]` | Reads the page through the Notion MCP server and lists drift from the repo: hand edits that will be overwritten, missing entries, extra rows | No |

What to expect:

- **Before a write, the agent shows the plan.** It asks you to confirm first when the
  plan includes archiving, a full reconcile, first-time key matching, or more than
  10 entities.
- **It never edits your files, commits, pushes or moves tags.** If something needs
  changing, it tells you which file to edit.
- **It never publishes.** You do that on GitHub. It never runs a production
  sync from your machine, and your `.env` holds only the staging token anyway.
- **About `--preview`:** draft content stays on staging until those files change
  again or a full reconcile runs. That's fine for a private copy.
- **Every run ends with a summary:** the result, the target and commit, the changes,
  warnings and errors, and the next step.

A typical loop:

```
edit content/…  →  /sync-notion check  →  /sync-notion staging --preview  →  look at staging
→  commit, PR, merge  →  look at staging  →  Run workflow with publish ticked
```

---

## Using the CLI directly

The agent is optional. Everything it does locally is one of these:

```bash
portfolio-sync status                          # markers per target vs HEAD
portfolio-sync validate                        # content checks, no Notion calls
portfolio-sync plan --target staging           # dry run; compares with Notion if NOTION_TOKEN is set
portfolio-sync plan --target staging --full    # dry run of a full reconcile
portfolio-sync sync --target staging           # write changes to staging
portfolio-sync sync --target staging --allow-dirty   # include uncommitted edits (preview)
portfolio-sync sync --target staging --since <ref>   # diff from a specific commit
portfolio-sync sync --target staging --skip-writeups # rows only, no write-up bodies
```

If `portfolio-sync` isn't on your PATH, run `PYTHONPATH=sync python -m portfolio_sync …`.

Leave `sync --target production`, `--update-tag` and `--push-tag` to the workflow.

Exit codes:

| Code | Meaning |
|---|---|
| `0` | OK, including "nothing to do" and "already includes" |
| `1` | Validation failed, or some entities failed (markers not moved) |
| `2` | Config, git or environment problem, or uncommitted changes without `--allow-dirty` |

---

## How changes are detected

- Each target has a marker: the git tag `notion/staging` or `notion/production`, on
  `origin`. A sync diffs `content/` and `config/` from the marker to `HEAD`, writes
  only the entities that changed, and then moves the marker.
- Local runs also record the last synced commit in `.notion-sync/state.json`
  (gitignored). The tool uses that when no tag is available.
- If there is no marker at all, the sync does a full reconcile.
- Within an entity, only fields that differ from Notion are written. Re-running a
  sync is safe.
- **Changes to `config/notion.yaml` are validated but not pushed.** After adding
  options or changing IDs, run a full reconcile (`--full`).
- If `content/about.md` is deleted, the About section in Notion is left as it is.
  If `content/career.yaml` is deleted, every keyed career row is archived.
- Archived pages can be restored from Notion's trash for 30 days.

The sync never touches:

- the inline databases' layout or views;
- the "Projects" sub-page, except to add or remove its links to project cards;
- the formula columns;
- the blank gallery row, which holds the "Projects" and "Paper Reviews" pages. Don't delete it;
- pages inside a write-up that have no file in the repo;
- blocks marked `notion:keep`.

---

## Troubleshooting

| Message | Fix |
|---|---|
| `'X' is not an allowed language (…)` | Add the option in Notion (both copies) and in `allowed:` in `config/notion.yaml`, or fix the typo |
| `target 'staging' has no home_page` | Fill in `targets.staging` or the `NOTION_STAGING_*` variables ([setup step 5](docs/SETUP.md)) |
| `NOTION_TOKEN is not set` | Locally: put the **staging** token in `.env`. In CI: add `NOTION_TOKEN` as a secret of the `notion-staging` or `production` environment ([setup step 8](docs/SETUP.md)) |
| Run summary says **Staging skipped** | The staging token or IDs are missing in CI. The summary lists which ones |
| `property 'Key' is missing in Notion` | Add a Text property `Key` to that database, in that copy ([setup step 3](docs/SETUP.md)) |
| `uncommitted changes under content/ or config/` | Commit them, or use `--allow-dirty` / `/sync-notion staging --preview` |
| A warning that write-up bodies were skipped | Rows, titles and icons were synced, but the write-up page bodies weren't |
| `no editable block before the databases to anchor the about section` | Add an "About me" heading at the very top of that Notion page by hand, then rerun |
| A Notion API error like `object_not_found` | That target's integration isn't connected to the page, or you're using the wrong token (the staging token can't see the live page) |
| Agent can't read Notion | In Claude Code run `/mcp` and authenticate `notion` |
| Agent can't trigger production | Run `gh auth login`, or use **Actions → Run workflow** on GitHub |
| "Promote to production" was skipped | `notion/production` already includes that commit. There was nothing new to publish |

