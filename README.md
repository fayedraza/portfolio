# Portfolio content → Notion

This repo is the **ground truth** for my Notion portfolio page ("Hi, I'm Fayed 👋"):
the About me section, the "My projects" gallery with a write-up page for each
project, and the Career Timeline. I edit Markdown and YAML here, and Notion is
updated from it only when I ask.

```
content/  ──(PR + merge to main)──►  GitHub workflow ──► staging copy (private)
                                                     └─(my approval)─► live page
        ▲
        └── /sync-notion in Claude Code: check, preview to staging, trigger publish, review drift
```

- **`portfolio-sync`** (in `sync/`) is the Python CLI that does the deterministic
  work. It validates `content/`, works out what changed since the last sync, and
  writes to Notion.
- **`notion-sync`** (in `.claude/`) is a Claude Code subagent that I call with
  `/sync-notion`. It runs the CLI for me, publishes only by triggering the GitHub
  workflow, and reads Notion through the Notion MCP server to spot hand edits.
  It never writes to the live page itself.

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
2. [One-time setup](#one-time-setup)
3. [Editing content](#editing-content)
4. [Publishing a change](#publishing-a-change)
5. [Calling the agent](#calling-the-agent)
6. [Using the CLI directly](#using-the-cli-directly)
7. [How changes are detected](#how-changes-are-detected)
8. [Troubleshooting](#troubleshooting)

---

## Repo layout

| Path | What it is |
|---|---|
| `content/about.md` | About me: the heading, paragraphs and links line at the top of the home page |
| `content/projects/<key>.md` | One file per project. The frontmatter is the gallery row; the body is the write-up page |
| `content/career.yaml` | Career Timeline rows |
| `templates/` | Copyable templates and authoring rules ([templates/README.md](templates/README.md)). Never synced |
| `schema/content.schema.json` | Structural description of the content files |
| `config/notion.yaml` | Notion page and data-source IDs for each target (`production`, `staging`), plus the allowed select options |
| `sync/portfolio_sync/` | The `portfolio-sync` CLI |
| `.claude/agents/notion-sync.md`, `.claude/commands/sync-notion.md` | The on-call agent and its `/sync-notion` command |
| `.mcp.json` | Hosted Notion MCP server, used read-only by the agent (OAuth, no secret in the file) |
| `.github/workflows/notion-sync.yml` | validate → stage → **Promote to production** (waits for my approval) |
| `.env.example` | Template for local secrets. Copy it to `.env`, which is never committed |

Some pieces are planned but may not be in the repo yet. Check before relying on them:

- `sync/portfolio_sync/writeup_agent.py`: writes the write-up page **bodies**. Without
  it, a sync still updates rows, titles and icons, and warns that bodies were skipped.
- `sync/bootstrap.py`: exports the current Notion page into `content/` once.
- `.github/workflows/notion-sync.yml`: the CI pipeline described below.

---

## One-time setup

### 1. Install the CLI

Python 3.10 or newer.

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e ".[agent]"            # or: pip install -e .   (without the write-up agent)
portfolio-sync --help
```

### 2. Create a Notion integration

1. Go to Notion → **Settings → Connections → Develop or manage integrations** (notion.so/profile/integrations).
2. Create an **internal** integration in your workspace. Give it the capabilities
   *Read content*, *Update content* and *Insert content*.
3. Copy the **Internal Integration Secret**. This is `NOTION_TOKEN`.
4. Open the live portfolio page, then **••• → Connections → add your integration**.
   Sub-pages and inline databases inherit the connection.

### 3. Add a `Key` property to both databases

In the "My projects" gallery and in "Career Timeline", add a **Text** property
named exactly `Key`. You can hide it from the views. The sync uses it to match
rows to files.

On the first run, rows without a key are matched another way, and then their
`Key` is filled in:

- gallery rows by GitHub URL;
- career rows by Name + Organization + Period.

Until `Key` exists, the sync reports `property 'Key' is missing` and its writes fail.

### 4. Make the private staging copy

1. Duplicate the portfolio page into a **private** page named "Portfolio – Staging".
   Don't publish it to the web.
2. Connect the integration to the copy (step 2.4). Make sure the copy's databases
   also have `Key` (step 3).
3. Fill in `targets.staging` in `config/notion.yaml`:
   - `home_page` and `projects_page`: the 32-character IDs at the end of each page's URL.
   - `gallery_data_source` and `career_data_source`: the **data-source** IDs of the
     duplicated databases. They are different from production's. Here is one way to
     read them: open each inline database as a full page, copy the database ID from
     the URL, and run:

     ```bash
     curl -s https://api.notion.com/v1/databases/<database-id> \
       -H "Authorization: Bearer $NOTION_TOKEN" \
       -H "Notion-Version: 2025-09-03" | python -m json.tool
     ```

     Copy the `id` under `data_sources`.

If you'd rather keep the staging IDs out of the public repo, leave them blank in
the YAML. Set `NOTION_STAGING_HOME_PAGE`, `NOTION_STAGING_PROJECTS_PAGE`,
`NOTION_STAGING_GALLERY_DATA_SOURCE` and `NOTION_STAGING_CAREER_DATA_SOURCE` in
`.env` instead, and as GitHub secrets too.

### 5. Local secrets

```bash
cp .env.example .env
```

| Variable | Needed for |
|---|---|
| `NOTION_TOKEN` | Any command that reads or writes Notion (`plan` with comparison, `sync`) |
| `ANTHROPIC_API_KEY` | The write-up agent (write-up page bodies) |
| `NOTION_SYNC_TARGET` | Default target when `--target` is omitted. Keep it `staging` |

`.env` is gitignored. Never commit it, and never paste the token into an issue or PR.

### 6. GitHub

In the repo's **Settings**:

- **Secrets and variables → Actions:** add `NOTION_TOKEN` and `ANTHROPIC_API_KEY`
  (and the staging ID variables, if you chose that route).
- **Environments → New environment → `production`:** add yourself as a
  **Required reviewer**. This is what makes "Promote to production" wait for you.
- **Actions → General → Workflow permissions:** allow read **and write**. The
  workflow pushes the marker tags `notion/staging` and `notion/production`.

### 7. Claude Code and the Notion MCP server

1. Install Claude Code and open it in this repo folder.
2. When asked, approve the project MCP server `notion` from `.mcp.json`.
3. Run `/mcp`, choose `notion` and sign in to Notion in the browser. You only do this once.
4. Optional: install the GitHub CLI and sign in (`gh auth login`) so that the agent can
   trigger the production workflow for you. Without it, the agent tells you which
   button to click.

### 8. First sync

If `sync/bootstrap.py` exists, use it to export the current page into `content/`.
Otherwise write the files by hand from `templates/`. Then:

1. Set each project's `writeup_title` to the **exact** title of its existing
   write-up page. That way the first run finds the page instead of creating a new one.
2. Commit, then preview on staging:
   ```bash
   portfolio-sync validate
   portfolio-sync plan --target staging --full
   ```
3. Read the plan:
   - "matched an existing row" lines are expected the first time;
   - `archive` lines are not.
4. Run `/sync-notion staging --full`, or `portfolio-sync sync --target staging --full`.
5. Check the staging page, then publish (see [Publishing a change](#publishing-a-change)).

---

## Editing content

Start from the templates. The full rules are in [templates/README.md](templates/README.md).

| To… | Do this |
|---|---|
| Change the About me text or links | Edit `content/about.md`. The body paragraphs, separated by blank lines, become Notion paragraphs |
| Add a project | Copy `templates/project.md` to `content/projects/<key>.md`, where `<key>` matches the `key:` field |
| Edit a project | Edit its frontmatter (gallery card) or its body (write-up page) |
| Remove a project | Delete its file. After approval, the gallery row and its write-up page are archived |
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
- **Hand-edited sub-pages** stay hand-edited while `manage_subpages: false`, which is
  the default. One example is "Claude Wrapper in Detail: Results and Lessons".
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
2. Merge to `main`. The workflow then runs:
   - **validate**: the same checks, no secrets needed.
   - **stage**: syncs what changed since tag `notion/staging` to the private copy,
     then moves the tag. The job summary shows a table of every entity and what
     changed, with a link to the staging page.
3. Look at the staging page.
4. In the workflow run, open **Review deployments**, tick `production` and choose
   **Approve and deploy**, or reject. Approval syncs the live page and moves
   `notion/production`.

The live page changes **only** in step 4. If you reject, the live page stays as it
was. The next approved run then includes those changes along with any newer ones.

To publish without a new merge (for example a full reconcile after changing
`config/notion.yaml`), run the workflow by hand:

- in GitHub: **Actions → Notion sync → Run workflow** on `main`, with `full` ticked if needed;
- or ask the agent: `/sync-notion production --full`.

---

## Calling the agent

Open Claude Code in this repo and use `/sync-notion`. You can also just ask in plain
words, for example "sync my portfolio to staging" or "what's changed since the last
publish?"

| Command | What it does | Writes to Notion? |
|---|---|---|
| `/sync-notion` or `/sync-notion status` | Shows the markers and what is on `main` but not yet on staging or production. Also lists uncommitted or unpushed content changes | No |
| `/sync-notion check` | `validate`, then a dry-run plan against staging | No |
| `/sync-notion staging` | Validates, plans, then syncs **committed** content to the staging copy | Staging only |
| `/sync-notion staging --full` | Same, but reconciles everything, archiving rows whose key is gone | Staging only |
| `/sync-notion staging --preview` | Includes **uncommitted** edits, so you can see a draft on staging | Staging only |
| `/sync-notion production [--full]` | Triggers the GitHub workflow on `main` and gives you the run link. You still approve on GitHub | Only after your approval |
| `/sync-notion review [staging\|production]` | Reads the page through the Notion MCP server and lists drift from the repo: hand edits that will be overwritten, missing entries, extra rows | No |

What to expect:

- **Before a write, the agent shows the plan.** It asks you to confirm first when the
  plan includes archiving, a full reconcile, first-time key matching, or more than
  10 entities.
- **It never edits your files, commits, pushes or moves tags.** If something needs
  changing, it tells you which file to edit.
- **It only publishes through the GitHub workflow.** It never runs a production
  sync from your machine.
- **About `--preview`:** draft content stays on staging until those files change
  again or a full reconcile runs. That's fine for a private copy.
- **Every run ends with a summary:** the result, the target and commit, the changes,
  warnings and errors, and the next step.

A typical loop:

```
edit content/…  →  /sync-notion check  →  /sync-notion staging --preview  →  look at staging
→  commit, PR, merge  →  approve "Promote to production" on GitHub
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

Leave `--target production`, `--update-tag` and `--push-tag` to the workflow.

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
- the "Projects" sub-page itself;
- the formula columns;
- the blank gallery row;
- sub-pages of write-ups with `manage_subpages: false`;
- blocks marked `notion:keep`.

---

## Troubleshooting

| Message | Fix |
|---|---|
| `'X' is not an allowed language (…)` | Add the option in Notion (both copies) and in `allowed:` in `config/notion.yaml`, or fix the typo |
| `target 'staging' has no home_page` | Fill in `targets.staging` (setup step 4) or the `NOTION_STAGING_*` variables |
| `NOTION_TOKEN is not set` | Add it to `.env` locally, or as a repo secret in CI |
| `property 'Key' is missing in Notion` | Add a Text property `Key` to that database, in that copy (setup step 3) |
| `uncommitted changes under content/ or config/` | Commit them, or use `--allow-dirty` / `/sync-notion staging --preview` |
| `Write-up agent not installed` | Rows were synced, but bodies weren't. Run `pip install -e ".[agent]"`, set `ANTHROPIC_API_KEY`, and make sure `sync/portfolio_sync/writeup_agent.py` exists |
| `no editable block before the databases to anchor the about section` | Add an "About me" heading at the very top of that Notion page by hand, then rerun |
| A Notion API error like `object_not_found` | The integration isn't connected to that page or its copy (setup step 2.4) |
| Agent can't read Notion | In Claude Code run `/mcp` and authenticate `notion` |
| Agent can't trigger production | Run `gh auth login`, or use **Actions → Run workflow** on GitHub |
| "Promote to production" was skipped | `notion/production` already includes that commit. There was nothing new to publish |

