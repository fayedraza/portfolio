---
description: Grammar, punctuation, heading, and formatting rules for all portfolio pages under content/.
---

# Portfolio Writing & Grammar Rules

Every agent creating or editing portfolio pages under `content/` (`about.md`, `projects/*.md`, `projects/*/*.md`, `research/*.md`, and `career.yaml`) **must** follow these rules. Most of them are also enforced automatically by `portfolio-sync validate` (`sync/portfolio_sync/style.py`).

## 1. Headings (`##`, `###`, `about.md` `heading`) & Table Column Headers

- **Use Title Case** on every Markdown heading (`##`, `###`), every Markdown table column header, and `content/about.md` `heading`.
  - Capitalize the first word, the last word, any word immediately after `:`, `—`, `–`, or a numbered prefix (`1.`, `1st:`), and all major words (including short verbs, pronouns, and adverbs like `Is`, `It`, `It's`, `Do`, `Be`, `Me`, `My`, `I`, `I'd`, `Are`, `How`, `Why`, `What`, `What's`, `Where`).
  - Keep minor words lowercase unless they are in a boundary position: `a, an, and, as, at, but, by, for, from, in, into, nor, of, on, onto, or, over, per, the, to, up, via, vs., with`.
  - Preserve acronyms and mixed-case technical terms as written (`AI`, `API`, `BAML`, `MCP`, `ACID`, `KV`, `GPU`, `LLMs`, `CI/CD`, `I/O`, `vLLM`, `FastAPI`, `FastMCP`, `PySpark`, `BMad`, `GitHub`, `PagedAttention`, `iOS`, `macOS`, backticked identifiers).
  - Examples: `## What Is It?`, `## What Does It Do?`, `## How It Works?`, `## Tech Stack`, `### 3. Watch and Steer`, `### What Surprised Me the Most?`; table headers like `| Part | Built With |`, `| At an Airport | In AI Agent Wrapper |`, `| Formula at the Time | Today's Formula |`.
- **End question-word headings and table column headers with `?`.** Any heading or table column header starting with `What`, `What's`, `Why`, `How`, `Where`, `When`, `Who`, or `Which` must end with `?` (e.g., `## Why I Built It?`, `## How It's Built?`, `## What's Next?`, `## Where It Stands?`, `| Agent | What It Does? |`).
- **Do not rename existing sub-page frontmatter `title` values** unless explicitly asked: `syncer.py` matches Notion child pages by exact `title`, so renaming creates a duplicate child page.

## 2. Grammar & Punctuation

- **Always use the Oxford (serial) comma** in lists of three or more items across prose, tables, captions, headings, and titles — place a comma between each item and before `and` / `or` (`a, b, and c`; e.g., `tokens, cost, and time`; `register, log in, and reset`; `Fraud Logic, BAML, and Dagger`; `Java, Python, Go, Apache Flink, Kafka, and AWS`).
- **Use standard American English grammar and clean sentence structure:**
  - Ensure subject-verb agreement, complete verb phrases (`is to continue making`, not `is continue to make`), and clear phrasing without run-on clauses.
  - Use a comma before non-restrictive `which` clauses (`such as Gemini, which leads to...`).
  - Use `vs.` with a period in prose (`quick update vs. a full agentic workflow`).
- **Keep the author's voice:** fix grammar, punctuation, and consistency issues without rewriting clear personal phrasing or removing technical details.

## 3. Inline Formatting & Whitespace

- **No split-word bolding:** never write `a**gentic workflow**`; bold complete words/phrases (`**agentic workflow**`).
- **No spaces inside bold markers:** write `**text**`, never `** text**` or `**text **`.
- **Clean spacing:** no double spaces in prose, no space before `,`, `.`, `;`, `?`, `!`, and no trailing whitespace.

## 4. Project & Research Page Structure

- **Unsplash photo attribution:** any Unsplash image on a project page must use the standard caption format:
  `![Photo by [Author Name](https://unsplash.com/@handle) on [Unsplash](https://unsplash.com/photos/...)](https://...)`
- **Footer order:** on `content/projects/<key>.md`, always place `## Read More` (when present) **before** `**Code:**`, and `**Code:**` **before** `**Last updated:**`.
- **Research paper layout:** on `content/research/<key>.md`, put full `First Last` author names in frontmatter `authors:`, keep `date:` (omit `venue:` and `summary:`), and prefer direct PDF or arXiv links for `url:`. Start the body directly with `## Overview` and do not add a pre-overview summary quote or duplicate `## Citation` section (the top header already displays authors, date, topics, and links). Format inline math with clean `$...$` LaTeX (rendered as native Notion equations), and nest analogies or examples one level under the concept bullet they illustrate (`  - **Example:** ...`).

## 5. Verification

Before finishing any edit under `content/`, always run:

```bash
pytest -q
portfolio-sync validate
```
