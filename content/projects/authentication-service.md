---
key: authentication-service
name: Authentication Service
icon: 🔐
summary: A login service with fraud detection that uses rules and an LLM to flag suspicious activity.
status: Past
dates:
  start: "2025-10-26"
  end: "2026-01-11"
language: Python
topics: [AI agents, Security]
github: https://github.com/fayedraza/authentication-service
front_image: https://opengraph.githubassets.com/1/fayedraza/authentication-service
---
## What is it?

Authentication Service is a login system that also looks for fraud. It handles sign-up, login and two-factor codes, and checks login activity for anything suspicious.

It hasn't been deployed yet. For now it's set up for local development and testing.

## What does it do?

- **Handles accounts.** People can register and log in through an API, or through a React developer portal that uses it.
- **Adds a second step to login.** Two-factor authentication uses a QR code to set up and a 6-digit code to sign in.
- **Flags suspicious logins.** Login events go to a separate server that assesses them with AI agents, or with a set of rules during development and as a fallback.
- **Simulates fraud.** A pipeline runs a simulation, has an AI agent analyze it, and opens a pull request with the report.

## Tech stack

| Part | Built with |
|---|---|
| Backend | Python, FastAPI, SQLAlchemy |
| Developer portal | React |
| Fraud detection | MCP, BAML, Gemini or Llama on Groq |
| Infrastructure | Docker, GitHub Actions, Dagger |
| Testing | pytest |

**Code:** [github.com/fayedraza/authentication-service](https://github.com/fayedraza/authentication-service)
