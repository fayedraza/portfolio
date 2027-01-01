---
# Copy to content/projects/<key>.md. The frontmatter is the "My projects" gallery row.
# Everything below the closing --- is the page that opens from the card.

key: my-project              # must equal the file name; stable match key (hidden "Key" property)
name: My Project             # gallery title
icon: "🧪"                    # emoji shown on the card and its page
summary: One sentence that says what it does and for whom.
status: Current              # an allowed Status option: Current | Past
dates:
  start: "2026-01-01"        # quoted ISO date; "Repo created"
  end: "2026-02-01"          # quoted ISO date; "Last push". Omit while still in progress
language: Python             # an allowed Language option
topics: [AI agents]          # allowed Topic options, at least one
github: https://github.com/your-username/my-project
front_image: https://raw.githubusercontent.com/your-username/my-project/main/docs/cover.png
manage_subpages: false       # optional; true syncs pages in content/projects/<key>/ into the write-up
---
## What is it?

One or two paragraphs explaining the project in plain terms: the problem and
what you built to solve it.

## What does it do?

- **First capability in one sentence.** A sentence or two of detail.
- **Second capability in one sentence.** A sentence or two of detail.
- **Third capability in one sentence.** A sentence or two of detail.

## Tech stack

| Part | Built with |
|---|---|
| Backend | Python, FastAPI |
| Frontend | React |
| AI | Claude via the Anthropic API |

**Code:** [github.com/your-username/my-project](https://github.com/your-username/my-project)
