#!/usr/bin/env bash
# Install the Claude Code setup from claude-setup/ into .claude/ and .mcp.json.
# Asks before overwriting any existing file that differs, and keeps a backup:
# the first one is <file>.bak, later ones are <file>.bak.<timestamp>.
#
# Usage: scripts/install-claude.sh [--dry-run]
set -euo pipefail

DRY_RUN=0
case "${1:-}" in
  "") ;;
  --dry-run) DRY_RUN=1 ;;
  -h|--help)
    echo "Usage: $0 [--dry-run]"
    echo "Copies claude-setup/ into .claude/ and .mcp.json, asking before overwriting."
    exit 0 ;;
  *) echo "Unknown option: $1" >&2; exit 2 ;;
esac

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC="$ROOT/claude-setup"

if [[ ! -d "$SRC" ]]; then
  echo "error: $SRC not found" >&2
  exit 2
fi

# source (relative to claude-setup/) -> destination (relative to repo root)
MAPPINGS=(
  "agents/notion-sync.md:.claude/agents/notion-sync.md"
  "agents/grammar-style.md:.claude/agents/grammar-style.md"
  "commands/sync-notion.md:.claude/commands/sync-notion.md"
  "commands/check-grammar.md:.claude/commands/check-grammar.md"
  "settings.json:.claude/settings.json"
  "mcp.json:.mcp.json"
)

# Can we ask? Prompts go through /dev/tty so piping the script still works.
can_prompt() { [[ -r /dev/tty && -w /dev/tty ]] && { : </dev/tty; } 2>/dev/null; }

confirm() {
  local prompt="$1" reply
  if ! can_prompt; then
    return 1
  fi
  printf '%s [y/N] ' "$prompt" >/dev/tty
  IFS= read -r reply </dev/tty || return 1
  [[ "$reply" == "y" || "$reply" == "Y" || "$reply" == "yes" ]]
}

installed=0; skipped=0; unchanged=0

for mapping in "${MAPPINGS[@]}"; do
  rel_src="${mapping%%:*}"
  rel_dest="${mapping#*:}"
  src="$SRC/$rel_src"
  dest="$ROOT/$rel_dest"

  if [[ ! -f "$src" ]]; then
    echo "error: missing source claude-setup/$rel_src" >&2
    exit 2
  fi

  # Never write through a symlink (it may point outside the repo, or dangle).
  if [[ -L "$dest" ]]; then
    echo "skipped    $rel_dest (symlink; replace it by hand)"
    skipped=$((skipped + 1))
    continue
  fi

  if [[ -e "$dest" ]]; then
    if cmp -s "$src" "$dest"; then
      echo "unchanged  $rel_dest"
      unchanged=$((unchanged + 1))
      continue
    fi
    echo "differs    $rel_dest"
    if (( DRY_RUN )); then
      echo "           (dry run: would show the diff and ask before overwriting)"
      skipped=$((skipped + 1))
      continue
    fi
    if ! can_prompt; then
      echo "           skipped (no terminal to ask; rerun interactively to overwrite)"
      skipped=$((skipped + 1))
      continue
    fi
    # The existing file may hold personal settings; show the diff only to the person being asked.
    if command -v diff >/dev/null 2>&1; then
      diff -u "$dest" "$src" | sed 's/^/    /' >/dev/tty || true
    fi
    backup="$dest.bak"
    if [[ -e "$backup" || -L "$backup" ]]; then
      backup="$dest.bak.$(date +%Y%m%d%H%M%S)"
    fi
    rel_backup="${backup#"$ROOT"/}"
    if confirm "Overwrite $rel_dest? A backup is kept as $rel_backup."; then
      cp -p "$dest" "$backup"
      cp "$src" "$dest"
      echo "replaced   $rel_dest (backup: $rel_backup)"
      installed=$((installed + 1))
    else
      echo "kept       $rel_dest"
      skipped=$((skipped + 1))
    fi
  else
    if (( DRY_RUN )); then
      echo "would add  $rel_dest"
      continue
    fi
    mkdir -p "$(dirname "$dest")"
    cp "$src" "$dest"
    echo "added      $rel_dest"
    installed=$((installed + 1))
  fi
done

echo
echo "Done: $installed installed, $unchanged unchanged, $skipped skipped."
if (( installed > 0 )); then
  cat <<'EOF'
Next:
  1. Open Claude Code in this repo and approve the project MCP server "notion".
  2. Run /mcp, choose "notion" and sign in to Notion in the browser (OAuth; no token is stored in the repo).
  3. Optional: `gh auth login` so the agent can read workflow runs.
  4. Try: /sync-notion status
EOF
fi
