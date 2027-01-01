# Content templates

The files in `content/` are the ground truth for the Notion portfolio. The sync
workflow reads them after a merge to `main`, stages the result to the private
staging copy, and promotes it to the live page after you approve it.

This folder holds templates to copy from. **The validator never reads
`templates/`**, because the placeholders here would not pass the checks.

| Template | Copy to | Becomes in Notion |
|---|---|---|
| `about.md` | `content/about.md` (one file) | The "About me" heading, paragraphs and links line on the home page |
| `project.md` | `content/projects/<key>.md` (one per project) | Frontmatter: a "My projects" gallery row. Body: the write-up, shown when you open the card |
| `research.md` | `content/research/<key>.md` (one per paper) | A child page under the "Research Papers" page with its metadata header and notes |
| `career.yaml` | entries go in `content/career.yaml` | "Career Timeline" rows |

## Rules the validator enforces

Run `portfolio-sync validate` (no secrets, no Notion calls). The same rules are
described for editors in `schema/content.schema.json`; option values come from
`config/notion.yaml`.

- **Keys.** Each project's `key` must equal its file name without `.md`. Keys
  are lowercase words joined by hyphens, for example `movie-idea-generator`.
  Career keys must be unique within `career.yaml`. After the first sync, keys
  are how rows are matched, so don't change a key unless you mean "a different
  entry". Renaming `name` is safe.
- **Dates.** Write dates as ISO dates. Quoting them (`"2026-09-07"`) is
  recommended; unquoted dates are accepted too. `end` can't be before `start`.
- **Select values.** `status`, `language`, each of `topics`, and the career
  `type` must already exist in `config/notion.yaml` under `allowed`. To add a
  new value, add the option in Notion (in production and staging) first, then
  in the config. Each project needs at least one topic, listed once.
- **No unknown fields.** A misspelled field such as `sumary:` fails validation
  instead of being silently ignored.
- **Optional fields.** Leaving out `front_image` or `icon` keeps whatever Notion
  has.

## Write-up bodies

All write-ups follow this pattern:

```
## What is it?          1–2 paragraphs
## What does it do?     bullets, each starting with a **bold lead-in sentence.**
## Tech stack           2-column table: | Part | Built with |
**Code:** [github.com/you/repo](https://github.com/you/repo)
```

You can add extra sections between these, as the Claude Wrapper write-up does.
Supported: `#`/`##`/`###` headings, paragraphs, `-` bullets, `1.` numbered items,
`>` quotes, `---` dividers, fenced code, pipe tables, `**bold**`,
`[label](https://...)` links and `[label](notion:<page-id>)` page mentions.

The sync compares each block with Notion and only writes what differs, so
re-running it never duplicates content.

Images and blocks the repo can't express:
- **New image:** commit it to the repo and reference it by its raw GitHub URL,
  on its own line:
  `![caption](https://raw.githubusercontent.com/<user>/<repo>/main/<path>.png)`.
  The caption can include a link, for example to credit a photo
- **Protected automatically:** images uploaded to Notion, sub-pages, inline
  databases, callouts, toggles, columns and anything else the converter can't
  produce are never deleted or rewritten. They stay where they are in Notion.
- **`<!-- notion:keep <block-id> -->`** protects one more block by ID. Block IDs
  differ between the staging and production copies, so use it only as an extra;
  `sync/bootstrap.py` writes these markers as reminders of where kept blocks sit.

**Pages inside a write-up.** Set `manage_subpages: true` in the project's file, then
add `content/projects/<key>/<name>.md` with a `title:` that matches the page's
exact title in Notion. A page that doesn't exist yet is created. Pages without a
file, and every page when it is `false` (the default), are left for hand editing.

## Deleting

Deleting `content/projects/<key>.md`, `content/research/<key>.md`, or removing an entry from `career.yaml`,
archives the matching Notion row or paper page. For a project, that includes its write-up, **including any hand-edited sub-pages inside it**. In production this
happens only after approval, and archived pages can be restored from Notion's
trash for 30 days. A run that would archive more than 3 rows, or every row of a
database, stops unless it is started with `--allow-mass-archive`.
