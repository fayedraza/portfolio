---
key: claude-wrapper
name: Claude Wrapper
icon: 🛫
summary: A web app to plan, run and steer a team of Claude agents, approving each step.
status: Current
dates:
  start: "2026-09-07"
  end: "2026-12-30"
language: Python
topics: [AI agents, Web]
github: https://github.com/fayedraza/claude-wrapper
front_image: https://raw.githubusercontent.com/fayedraza/claude-wrapper/main/docs/images/readme/canvas.png
writeup_title: "Claude Wrapper: A Control Tower for AI Agents"
manage_subpages: true
---
<!-- notion:keep 447d0721050a81f3bfd9fe20f5f583ba uploaded image -->

## What is it?

Claude Wrapper is a web app that runs on your own computer and gives you one place to direct a team of Claude agents. You describe a task, the agents plan it and work on it, and you approve what they do along the way.

![The run canvas, with finished, working and planned agents. Screenshots show the real app with a made-up project and figures.](https://raw.githubusercontent.com/fayedraza/claude-wrapper/main/docs/images/readme/canvas.png)

## What does it do?

- **Plans the work.** It breaks a feature into agents and shows which ones depend on each other, before any of them start.
- **Shows every agent on one screen.** The **canvas** shows all the agents running at once and how they connect. The **list** shows one row per agent, with its status, tokens and time.
- **Estimates tokens, cost and time.** You see the figures for each agent up front, then compare them with real usage.
- **Connects to outside services.** Agents use MCP servers to reach other services. When there's no suitable one, the app can build a custom server from the service's API, using FastMCP. Nothing is used until you approve it.

## Why I built it

Running several Claude agents from the command line means switching between shells to see what each one is doing. That gets tiring, especially on a small screen. It's also hard to see the plan, or what it will cost, before the work starts.

I wanted one interface that made Claude easier to direct, and kept me in charge of what it does.

## Why flights?

Running a team of agents is a lot like running an airport. Many flights are in the air at once, some can't leave until another lands, and each needs a route that doesn't waste fuel. Pilots fly the planes, but the control tower keeps them in order.

| At an airport | In Claude Wrapper |
|---|---|
| **Flight** | An agent working on one part of the task |
| **Control tower** | The orchestrator, which decides when each agent starts |
| **Flight plan** | The proposed agents, their order and their estimates |
| **Pre-flight check** | You approve what each agent may use before it starts |
| **Flight path** | The route an agent takes through the information it needs |
| **Fuel** | Tokens: a more direct route uses fewer |
| **Connecting flight** | An agent that waits for another agent's results |
| **Radar screen** | The canvas, showing every agent at once |
| **Flight recorder** | The replay of the steps an agent really took |

The comparison also explains the main idea: you don't have to fly every plane yourself, but you should always be able to see where they are and step in.

## How it works

### 1. Plan

Describe the task in plain language. Claude proposes the agents, what each one does, and an estimate of its tokens, time and cost.

![A task and the agents proposed for it](https://raw.githubusercontent.com/fayedraza/claude-wrapper/main/docs/images/readme/plan.png)

### 2. Approve

Choose which files and MCP servers each agent may use.

### 3. Watch and steer

Follow the run on the canvas or the list. When an agent needs a decision, it stops and asks.

![An agent's question, with options to decide or to ask for something first](https://raw.githubusercontent.com/fayedraza/claude-wrapper/main/docs/images/readme/question.png)

### 4. Review the files

See what is new and what changes, and choose what to save. You can then push it to GitHub.

![Proposed files, with lines added and removed](https://raw.githubusercontent.com/fayedraza/claude-wrapper/main/docs/images/readme/review-files.png)

### 5. Look back

The **summary** compares the run with its estimate, and the **replay** shows the steps each agent really took.

## Tech stack

| Part | Built with |
|---|---|
| Web app | Next.js, React, TypeScript, Tailwind CSS |
| Canvas | React Flow |
| Backend | Python, FastAPI |
| Running the agents | LangGraph, Claude API |
| Connecting to services | MCP, FastMCP |
| Saving progress | Redis |
| Testing | Playwright, pytest |

## Read more

Results from real projects, expected vs. actual cost, how it's built, what broke and what I learned:

<!-- The page 'Claude Wrapper in Detail: Results and Lessons' sits here. Its text is in claude-wrapper/details.md -->

**Code:** [github.com/fayedraza/claude-wrapper](https://github.com/fayedraza/claude-wrapper)
