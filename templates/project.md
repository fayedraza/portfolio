---
# Copy to content/projects/<key>.md. The frontmatter is the "My projects" gallery row.
# Everything below the closing --- is the write-up page under "Projects".

key: my-project              # must equal the file name; stable match key (hidden "Key" property)
name: My Project             # gallery title
icon: "🧪"                    # emoji used for the row and the write-up page
summary: One sentence that says what it does and for whom.
status: Current              # an allowed Status option: Current | Past
dates:
  start: "2026-01-01"        # quoted ISO date; "Repo created"
  end: "2026-02-01"          # quoted ISO date; "Last push". Omit while still in progress
language: Python             # an allowed Language option
topics: [AI agents]          # allowed Topic options, at least one
github: https://github.com/your-username/my-project
front_image: https://unsplash.com/photos/a-stack-of-different-colored-folders-on-a-white-background--2D4tjno5fY
writeup_title: "My Project: A Short Subtitle"   # optional; defaults to `name`
manage_subpages: false       # optional; false leaves sub-pages inside the write-up hand-edited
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


