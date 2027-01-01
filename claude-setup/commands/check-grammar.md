---
description: Audit or fix grammar, headings, Oxford commas, and writing-style rules across content/
argument-hint: "[check | fix] [optional file path(s)]"
---

Use the **grammar-style** subagent to handle this request.

Arguments: `$ARGUMENTS`

How to read the arguments:
- `check` → run `portfolio-sync validate` and review the target `content/` files without editing them; list every rule violation and grammar suggestion.
- `fix` or empty → run `portfolio-sync validate`, fix deterministic rule violations and clear grammar errors in the target `content/` files (or all `content/` files if none specified), then re-run `pytest -q` and `portfolio-sync validate`.
- If specific file paths are provided, focus on those files.

Follow the subagent's hard rules, and end with a concise summary grouped by file.
