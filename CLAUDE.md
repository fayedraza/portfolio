# Repository Instructions (Portfolio → Notion Sync)

Read this before making any changes to this repository.

## 1. Always start from the latest `main`

Before editing any file, make sure your working tree is up to date with `origin/main` (`git pull --ff-only origin main`). Branching off an older commit causes missing files, stale schemas, and merge conflicts.

## 2. Edit `content/` — never `templates/` — for portfolio updates

Only files under `content/` are synced to Notion. Changes to `templates/`, `schema/`, or `README.md` alone **do not** trigger the Notion sync workflow on merge.

| What you want to change | File to edit |
|---|---|
| About me text, top links (`GitHub · Projects · Research Papers · Resume · LinkedIn · Email`), or resume | `content/about.md` (PDF in `content/resume/`) |
| A project card, cover image, or write-up | `content/projects/<key>.md` |
| A sub-page inside a project write-up | `content/projects/<key>/<name>.md` (requires `manage_subpages: true`) |
| A research paper page | `content/research/<key>.md` |
| Career Timeline entries | `content/career.yaml` |
| Project diagrams / committed images | `images/<name>.png` (referenced via `https://raw.githubusercontent.com/fayedraza/portfolio/main/images/<name>.png`) |

### Rules for `content/`
- **Never edit `templates/`** when asked to update the portfolio's live content. Keep `templates/` generic (no personal URLs or emails).
- **Check allowed fields** in `schema/content.schema.json` and `sync/portfolio_sync/content.py` before editing frontmatter. Do not add removed fields such as `writeup_title`.
- **Direct image URLs only:** `front_image` and inline `![](...)` images must be direct image URLs (e.g., `https://images.unsplash.com/photo-...` or `https://raw.githubusercontent.com/...`), never HTML page links like `https://unsplash.com/photos/...`.
- **Select options:** `status`, `language`, `topics` (on projects), and `type` (on career entries) must match `allowed:` in `config/notion.yaml` (which mirrors Notion's actual select options). Do not add options to `config/notion.yaml` unless they exist in Notion too.
- **Database views:** Inline database views/tabs (like Career Timeline views) are managed in Notion directly; `portfolio-sync` only syncs rows, never views or layouts.

## 3. Sync code lives under `sync/portfolio_sync/`

Per `pyproject.toml` (`where = ["sync"]`), the Python package lives in `sync/portfolio_sync/` — **never** create a top-level `portfolio_sync/` directory.

Key modules:
- `sync/portfolio_sync/config.py` — target IDs and settings (`config/notion.yaml`)
- `sync/portfolio_sync/content.py` — parsing and validation for `content/`
- `sync/portfolio_sync/changes.py` — git diff → `ChangeSet`
- `sync/portfolio_sync/mapping.py` — repo entities → Notion properties/blocks
- `sync/portfolio_sync/syncer.py` — applies `ChangeSet` to Notion via `notion_api.py`
- `sync/portfolio_sync/writeup_agent.py` — deterministic Markdown → Notion block differ

## 4. How the GitHub workflow triggers

In `.github/workflows/notion-sync.yml`:
- **Every PR:** runs `Validate content` (`pytest -q` and `portfolio-sync validate`).
- **Push/merge to `main`:** stages to the private Notion staging copy **only** when the merge changes `content/**`, `config/**`, `sync/**`, or `pyproject.toml`.
- **Production:** never updated automatically on merge; requires manual **Run workflow** with `publish` ticked (and `full` ticked after code/config changes).

## 5. Always verify before committing

```bash
pytest -q
portfolio-sync validate
```
