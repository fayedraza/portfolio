# One-time setup

Work through this list in order. Each step says what to do and how to check it.
Nothing here stores a secret in the repo. Notion tokens live only in:
- your local `.env`, which is gitignored and holds the **staging** token only;
- your current shell, only for the commands that need it;
- GitHub environment secrets.

The pipeline when everything is done:

```
content/ ─(merge to main)─► validate ─► stage (notion-staging env, staging token)
                                          └─► promote (production env, production token)
                                              only from Run workflow with publish ticked,
                                              if PRODUCTION_ENABLED=true and staging ran
```

---

## ☐ 1. Install the CLI

You need Python 3.10 or newer.

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
portfolio-sync --help
pytest -q                            # unit tests; Notion is stubbed, no token needed
```

**Check:** `portfolio-sync --help` prints the commands and `pytest` passes.

---

## ☐ 2. Create two Notion integrations, one per target

Use separate tokens, so that a leaked or misused staging token can never touch the live page.

1. Open Notion → **Settings → Connections → Develop or manage integrations** (notion.so/profile/integrations).
2. Create an **internal** integration named `portfolio-sync production`.
   - Give it the capabilities *Read content*, *Update content* and *Insert content*.
   - Open the **live** portfolio page, then **••• → Connections**, and add this integration.
3. Create a second internal integration named `portfolio-sync staging`, with the same capabilities.
   - Don't connect it to anything yet. You'll connect it to the staging copy in step 5.
4. Keep both **Internal Integration Secrets** in your password manager. You'll paste each one into exactly one place:

| Token | Goes into |
|---|---|
| staging | your local `.env` (step 6) and the `notion-staging` GitHub environment (step 8) |
| production | the `production` GitHub environment (step 8). Locally, it is only typed into the shell for steps 4 and 11 |

**Check:** the live page's **Connections** list shows only the production integration.

---

## ☑ 3. Add a `Key` property to both live databases

> Done on 2026-12-31.

In the live page's "My projects" gallery and in "Career Timeline":
- add a **Text** property named exactly `Key`;
- you can hide it from the views.

Do this **before** duplicating the page in step 5, so that the staging copy gets the property too.

The sync uses `Key` to match rows to files. Today no row has a `Key`, so on each target's first sync the rows are matched another way, and their `Key` is then filled in. The exact fallback rule is in `sync/portfolio_sync/mapping.py`. If the plan in step 7 shows a **create** line for an entry that already exists in Notion, the fallback didn't match it. Compare that entry's fields (name, organization, period, GitHub URL) with Notion before you sync.

**Keep the blank "New page" row in the gallery.** The "Projects" and "Paper Reviews" pages live inside it so they show only once on the home page (as links in the top bar) and don't appear as extra blocks at the bottom of the home page or in the sidebar. Deleting the row also deletes Projects and Paper Reviews. The gallery view hides the row with the filter **Name is not empty**. Both copies are set up this way, and the sync never moves those pages or archives the row.

---

## ☐ 4. Compare the live page with `content/` (read-only)

`content/` already holds the portfolio as read from the live page on 2026-12-31, with a few deliberate choices:
- short career keys;
- no end date on the current Capital One role;
- topics in sorted order.

`sync/bootstrap.py` reads the live page and writes `about.md`, `projects/<key>.md` and `career.yaml`. It never writes to Notion. Run it to check that nothing changed in Notion since then. Give it the **production** token for this one shell only:

```bash
read -rsp "Production Notion token: " NOTION_TOKEN && export NOTION_TOKEN && echo
PYTHONPATH=sync python sync/bootstrap.py --target production
unset NOTION_TOKEN
diff -ru exports/content content
```

- The output goes to `exports/content/`, which is gitignored. Add `--force` to overwrite an earlier export.
- **Don't copy the export over `content/`.** It would replace the chosen career keys with generated ones. Keys are permanent once synced.

Expected differences, which you can ignore:
- the career keys;
- the Capital One Software Engineer `dates.end`;
- topic order.

Act on anything else:
- **Text that differs.** Someone edited Notion after the snapshot. Copy that text into the matching file by hand.
- **The hero image of the AI Agent Wrapper write-up.** Check that the block ID bootstrap prints for it matches the `<!-- notion:keep … -->` line in `content/projects/ai-agent.md`, and fix the ID if not.
- **An uploaded front image** that bootstrap reports. Remove `front_image` from that project, so the sync keeps Notion's image.
- **Inline elements exported as plain text.** Check those lines.

**Check:**
- `portfolio-sync validate` exits 0;
- `git diff content/` shows only the edits you made on purpose.

---

## ☐ 5. Make the private staging copy

> The copy was made on 2026-12-31 and its IDs are in `config/notion.yaml`. Only part 2 is left: connect the **staging** integration to it.

1. Duplicate the live page into a **private** page named "Portfolio – Staging". Don't publish it to the web.
2. On the copy, open **••• → Connections** and add the **staging** integration. Remove the production integration if it was copied along.
3. Confirm that both of the copy's databases have the `Key` property (step 3).
4. Collect the four staging IDs:
   - `home_page` and `projects_page`: the 32-character IDs at the end of each page's URL.
   - `gallery_data_source` and `career_data_source`: the **data-source** IDs of the copied databases. They differ from production's. To read them:
     1. Open each inline database as a full page and copy the database ID from the URL.
     2. Run this, with the **staging** token in the shell. Use the `notion_api_version` from `config/notion.yaml` as `Notion-Version`:

     ```bash
     read -rsp "Staging Notion token: " NOTION_TOKEN && export NOTION_TOKEN && echo
     curl -s https://api.notion.com/v1/databases/<database-id> \
       -H "Authorization: Bearer $NOTION_TOKEN" \
       -H "Notion-Version: 2025-09-03" | python -m json.tool
     unset NOTION_TOKEN
     ```

     3. Copy the `id` under `data_sources`.

5. Decide where the IDs live:
   - **in the repo:** fill in `targets.staging` in `config/notion.yaml`; or
   - **outside the repo:** leave them blank in the YAML. Set `NOTION_STAGING_HOME_PAGE`, `NOTION_STAGING_PROJECTS_PAGE`, `NOTION_STAGING_GALLERY_DATA_SOURCE` and `NOTION_STAGING_CAREER_DATA_SOURCE` in `.env` (step 6) and as GitHub **variables** (step 8).

---

## ☐ 6. Local `.env` (staging token only)

```bash
cp .env.example .env
```

| Variable | Value |
|---|---|
| `NOTION_TOKEN` | the **staging** token |
| `NOTION_SYNC_TARGET` | `staging` |
| `NOTION_STAGING_*` | only if you chose to keep the staging IDs outside the repo (step 5) |

`.env` is gitignored. Never commit it, and never paste a token into an issue, PR or chat.

The production token never goes in `.env`. Because of that, a local `--target production` sync can't reach the live page, even by mistake.

**Check:** `portfolio-sync plan --target staging` runs without `NOTION_TOKEN is not set` or `target 'staging' has no home_page`.

---

## ☐ 7. First sync to staging, from your machine

1. Commit the content on a branch.
2. Preview the plan:
   ```bash
   portfolio-sync validate
   portfolio-sync plan --target staging --full
   ```
3. Read the plan:
   - "matched an existing row" lines are expected this time;
   - `archive` lines are **not** expected;
   - `create` lines for entries that already exist in the copy are **not** expected either.

   If you see either kind, stop and find out why before going on (see step 3).
4. Write to staging:
   ```bash
   portfolio-sync sync --target staging --full
   ```
5. Open the staging page.

**Check:** the staging copy looks like the live page, and every row now has a `Key`.

---

## ☐ 8. GitHub settings

All of these are under the repo's **Settings**.

1. **Actions → General → Workflow permissions:** leave it at **Read repository contents**. The workflow asks for `contents: write` only in the two jobs that push the `notion/staging` and `notion/production` tags. Widen it only if the first `stage` run fails to push its tag with a 403 (some organization policies block job-level elevation).
2. **Environments → New environment → `notion-staging`:**
   - Secret `NOTION_TOKEN` = the **staging** token.
   - Optional: variables `NOTION_STAGING_HOME_PAGE`, `NOTION_STAGING_PROJECTS_PAGE`, `NOTION_STAGING_GALLERY_DATA_SOURCE` and `NOTION_STAGING_CAREER_DATA_SOURCE`, if you kept the staging IDs out of the YAML. These are **variables**, not secrets: the workflow reads them as `vars.*`.
   - Optional: **Deployment branches → Selected branches → `main`**.
3. **Environments → New environment → `production`:**
   - Secret `NOTION_TOKEN` = the **production** token.
   - **Required reviewers:** add yourself, and leave **Prevent self-review** off. Publishing then waits for your approval. Staging needs none. GitHub offers this on public repos and some paid plans.
     > Done on 2026-12-31.
   - **Deployment branches → Selected branches → `main`**.
4. **Secrets and variables → Actions → Repository secrets:** make sure there is **no** repository-level `NOTION_TOKEN`. Each job must get its token only from its own environment.
5. **Don't create `PRODUCTION_ENABLED` yet.** That's step 11.

**Check:** the **Environments** page lists `notion-staging` and `production`, each with one secret, `NOTION_TOKEN`.

---

## ☐ 9. Claude Code agent (`claude-setup/`)

The agent's files are kept in `claude-setup/`. Install them into `.claude/` and `.mcp.json`:

```bash
scripts/install-claude.sh --dry-run    # shows what would be added or changed
scripts/install-claude.sh              # asks before overwriting; keeps a backup
```

Then:

1. Open Claude Code in this repo and approve the project MCP server `notion`.
2. Run `/mcp`, choose `notion` and sign in to Notion in the browser. This uses OAuth, so no token is stored in the repo.
   - Note the tool names it lists. Every tool that isn't search or fetch should appear in the `deny` list of `.claude/settings.json`. Add any that are missing to `claude-setup/settings.json` and reinstall.
3. Optional: `gh auth login`, so the agent can read workflow runs. It can't publish, approve deployments or change variables.
4. Run `/sync-notion status`.

**Check:** `/sync-notion status` reports the markers, or "never synced" before the first CI run.

---

## ☐ 10. Merge to `main` and watch the stage job

Open a PR with the content from step 7 and merge it. Then, in **Actions → Notion sync**:

- **validate** runs the tests and `portfolio-sync validate`.
- **stage** syncs to the staging copy and moves `notion/staging`.
  - The first run has no marker, so it does a full reconcile. That's safe after step 7, because only differences are written.
  - If the token or the staging IDs are missing, stage **skips** with a notice instead of failing. The run summary says what's missing.
- **promote** is skipped. The summary ends with "Not promoted: only staging was updated". That's expected after every merge.

**Check:** the run is green, the summary shows a staging table, and `notion/staging` exists on GitHub.

---

## ☐ 11. Turn on production

1. Optional: preview the live changes read-only, with the production token in this shell only:
   ```bash
   read -rsp "Production Notion token: " NOTION_TOKEN && export NOTION_TOKEN && echo
   portfolio-sync plan --target production --full
   unset NOTION_TOKEN
   ```
   Or run `/sync-notion review production` to list the hand edits that the first sync will overwrite.
2. **Settings → Secrets and variables → Actions → Variables → New repository variable:** `PRODUCTION_ENABLED` = `true`.
   - It must be a **repository** variable, not an environment variable. The `promote` job checks it before it enters the `production` environment, so it can't see environment variables.
3. Run the first publish as a full reconcile:
   **Actions → Notion sync → Run workflow** on `main`, with `publish` and `full` ticked.
4. If you set required reviewers, open **Review deployments** in the run and approve it.

**Check:**
- the live page is unchanged except for the intended differences;
- live rows now have a `Key`;
- `notion/production` exists.

From now on, see [Publishing a change](../README.md#publishing-a-change).

To pause publishing at any time, set `PRODUCTION_ENABLED` to anything other than `true`, or delete it. Staging keeps working, and production is never promoted from a run where staging was skipped.
