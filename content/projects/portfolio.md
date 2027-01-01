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
front_image: https://images.unsplash.com/photo-1585776245991-cf89dd7fc73a?q=80&w=1200&auto=format&fit=crop
writeup_title: "Portfolio Sync: Automated Notion Deployment Patterns"
manage_subpages: false
---
## What is it?

Portfolio Sync is an automation tool and repository framework designed to streamline how portfolio content, projects, and career milestones are managed and published. Instead of manually editing pages in Notion or maintaining duplicate site files, this project uses a GitOps-inspired workflow where Markdown files and structured configs act as the single source of truth.

The repository automates synchronization between version-controlled content and Notion databases, ensuring that portfolio viewers and the live database always reflect the latest updates without manual web UI intervention.

## What does it do?

- **Content-as-Code Sync.** Automatically validates and syncs local Markdown write-ups, project metadata, and career history directly to Notion pages and databases.
- **Automated CI/CD Workflows.** Leverages GitHub Actions to trigger dry-runs, validations, and production syncs whenever updates are pushed to the main branch.
- **Schema Validation & Staging.** Enforces strict schema validation against allowed topics, languages, and statuses to prevent sync errors and maintain data integrity.

## Tech stack

| Part | Built with |
|---|---|
| Core Engine | Python |
| CI/CD | GitHub Actions |
| Remote Sync | Notion API |
| Storage | Markdown, YAML |

**Code:** [github.com/fayedraza/portfolio](https://github.com/fayedraza/portfolio)
