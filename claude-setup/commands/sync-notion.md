---
description: Check, preview to staging, trigger the production publish, or review Notion drift for the portfolio
argument-hint: "[status | check | staging [--full] [--preview] | production [--full] | review [staging|production]]"
---

Use the **notion-sync** subagent to handle this request.

Arguments: `$ARGUMENTS`

How to read the arguments:
- empty or `status` → **status**
- `check` → **check**
- `staging`, with optional `--full` and/or `--preview` → **staging**
- `production`, with optional `--full` → **production** (trigger the GitHub workflow only; never sync production locally)
- `review`, with optional `staging` or `production` (default `production`) → **review**
- anything else → treat it as a plain-language request and pick the closest mode. If unsure, ask.

Follow the subagent's hard rules, and end with its summary.
