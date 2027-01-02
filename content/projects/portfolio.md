---
key: portfolio
name: Portfolio Sync
icon: "🔄"
summary: Automated deployment patterns and CI/CD pipelines for syncing portfolio content updates directly to Notion.
status: Current
dates:
  start: "2024-01-01"
language: Python
topics: [Web]
github: https://github.com/fayedraza/portfolio
front_image: https://images.unsplash.com/photo-1733878860275-d1692966ccf4?q=80&w=1200&auto=format&fit=crop
manage_subpages: false
---
![Photo by [Dollar Gill](https://unsplash.com/@dollargill) on [Unsplash](https://unsplash.com/photos/a-stack-of-different-colored-folders-on-a-white-background--2D4tjno5fY)](https://images.unsplash.com/photo-1733878860275-d1692966ccf4?q=80&w=1200&auto=format&fit=crop)

## What Is It?

Portfolio Sync is an automation tool and repository framework designed to streamline how portfolio content, projects, and career milestones are managed and published. Instead of manually editing pages in Notion or maintaining duplicate site files, this project uses a GitOps-inspired workflow where markdown files and structured configs act as the single source of truth.

The repository automates synchronization between version-controlled content and Notion databases, ensuring that portfolio viewers and the live database always reflect the latest updates without manual web UI intervention.

## What Does It Do?

- **Content-as-Code Sync.** Automatically validates and syncs local markdown write-ups, project metadata, and career history directly to Notion pages and databases.
- **Automated CI/CD Workflows.** Leverages GitHub Actions to trigger dry-runs, validations, and production syncs whenever updates are pushed to the main branch.
- **Schema Validation & Staging.** Enforces strict schema validation against allowed topics, languages, and statuses to prevent sync errors and maintain data integrity.

## How It Works?

![How portfolio changes sync from GitHub to Notion](https://raw.githubusercontent.com/fayedraza/portfolio/main/images/portfolio-diagram.png)

1. **Validate on every PR.** Unit tests and `portfolio-sync validate` check front matter, dates, URLs, and allowed Notion select options before anything can merge.
2. **Stage automatically on merge.** Merging to `main` diffs changes since the `notion/staging` tag and updates a private staging copy in Notion.
3. **Promote to production on approval.** Publishing to the live page requires manually running the workflow with `publish` ticked and approving the production deployment.

## Tech Stack

| Part | Built with |
|---|---|
| Core Engine | Python |
| CI/CD | GitHub Actions |
| Remote Sync | Notion API |
| Storage | Markdown, YAML |

**Code:** [github.com/fayedraza/portfolio](https://github.com/fayedraza/portfolio)

**Last updated:** December 2026

