---
key: ai-agent
name: AI Agent Wrapper
icon: 🛫
summary: A web app to plan, run, and steer a team of AI agents across any model, with a toggle to regular chat for smaller updates.
status: Current
dates:
  start: "2026-09-07"
  end: "2027-01-01"
language: Python
topics: [AI agents, Web]
github: https://github.com/fayedraza/ai-agent-wrapper
front_image: https://raw.githubusercontent.com/fayedraza/portfolio/main/images/ai-agent-canvas.png
manage_subpages: true
---
![Photo by [Aaron Boucicault](https://unsplash.com/@nwiths) on [Unsplash](https://unsplash.com/photos/an-airport-with-several-planes-parked-on-the-tarmac-fchUEkQKl1U)](https://raw.githubusercontent.com/fayedraza/portfolio/main/images/ai-agent-airport.jpg)

## What Is It?

AI Agent Wrapper is a web app that runs on your own computer and gives you one place to direct a team of AI agents across any model. You describe a task, the agents plan it and work on it, and you approve what they do along the way.

It replaces tedious command-line workflows with a single visual interface featuring side-by-side diff previews and one-click actions. A toggle in the workspace lets you switch anytime between **agentic workflow** (for new projects and multi-step features) and **regular chat** (for quick questions and smaller, targeted updates without full planning overhead), making it practical for any task size.

![The run canvas, with finished, working, and planned agents.](https://raw.githubusercontent.com/fayedraza/portfolio/main/images/ai-agent-canvas.png)

## What Does It Do?

- **Toggles between agentic workflow and regular chat.** Switch right from the workspace between full multi-agent runs for larger features and **regular chat** for smaller updates and quick questions — with optional repo and custom-file context, streaming replies, side-by-side proposed diffs, safe file writes, and direct GitHub push/PR without spinning up a full plan.
- **Supports all models.** Runs can use models across providers, letting you pick the model that fits the task and budget.
- **Plans the work with structured methods.** It breaks a feature into agents and shows which ones depend on each other before any of them start. You can also turn on **BMad**-style planning to draft and approve a structured spec (stories, acceptance criteria, and capabilities) first — bringing a familiar planning pattern and team-of-agents pattern into the app so it works like **BMad as an interface**.
- **Shows every agent on one screen.** The **canvas** shows all the agents running at once and how they connect. The **list** shows one row per agent, with its status, tokens, and time.
- **Estimates tokens, cost, and time.** You see the figures for each agent up front, then compare them with real usage.
- **Connects to outside services.** Agents use MCP servers to reach other services. When there's no suitable one, the app can build a custom server from the service's API, using FastMCP. Nothing is used until you approve it.

## Why I Built It?

Running several AI agents from the command line means switching between shells to see what each one is doing. That gets tiring, especially on a small screen. It's also hard to see the plan, or what it will cost, before the work starts.

I wanted one interface that made any AI model easier to direct, and kept me in charge of what it does.

## Why Flights?

Running a team of agents is a lot like running an airport. Many flights are in the air at once, some can't leave until another lands, and each needs a route that doesn't waste fuel. Pilots fly the planes, but the control tower keeps them in order.

| At an airport | In AI Agent Wrapper |
|---|---|
| **Flight** | An agent working on one part of the task |
| **Control tower** | The orchestrator, which decides when each agent starts |
| **Flight plan** | The proposed agents, their order, and their estimates |
| **Pre-flight check** | You approve what each agent may use before it starts |
| **Flight path** | The route an agent takes through the information it needs |
| **Fuel** | Tokens: a more direct route uses fewer |
| **Connecting flight** | An agent that waits for another agent's results |
| **Radar screen** | The canvas, showing every agent at once |
| **Flight recorder** | The replay of the steps an agent really took |

The comparison also explains the main idea: you don't have to fly every plane yourself, but you should always be able to see where they are and step in.

## How It Works?

![Switching between Agentic workflow for larger features and Regular chat for smaller updates](https://raw.githubusercontent.com/fayedraza/portfolio/main/images/ai-agent-workflow-diagram.png)

After choosing a project and model, toggle between **Regular chat** and **Agentic workflow** depending on the size of the job.

### For Quick Updates: Regular Chat

For smaller updates or quick questions, switch the toggle to **regular chat**. You get a direct multi-turn conversation with optional repo and custom-file context, streaming replies, and proposed file diffs side by side — so you can review, write, and push to GitHub without spinning up a full multi-agent plan.

![Multi-turn Regular chat showing the workspace mode toggle, custom file context, and side-by-side proposed file diffs](https://raw.githubusercontent.com/fayedraza/portfolio/main/images/ai-agent-chat.png)

### For Agentic Workflow Builds

### 1. Plan

For new projects or larger features, switch to **agentic workflow**, describe the task in plain language, and pick your model. Either decompose the task straight into agents or turn on **Plan with BMad** to draft and approve a spec (stories and acceptance criteria) first, before agents are planned along with an estimate of tokens, time, and cost.

![A task and the agents proposed for it, with the agentic workflow and regular chat toggle, plan with BMad switch, and per-agent model selector](https://raw.githubusercontent.com/fayedraza/portfolio/main/images/ai-agent-plan.png)

### 2. Approve

Choose which files and MCP servers each agent may use.

### 3. Watch and Steer

Follow the run on the canvas or the list. When an agent needs a decision, it stops and asks.

![An agent's question, with options to decide or to ask for something first](https://raw.githubusercontent.com/fayedraza/portfolio/main/images/ai-agent-question.png)

### 4. Review the Files

See what is new and what changes, and choose what to save. You can then push it to GitHub.

![Proposed files, with lines added and removed](https://raw.githubusercontent.com/fayedraza/portfolio/main/images/ai-agent-review-files.png)

### 5. Look Back

The **summary** compares the run with its estimate, and the **replay** shows the steps each agent really took.

![Replay of an agent's run, showing the steps it took, the tools it called, and its token and time usage against estimates](https://raw.githubusercontent.com/fayedraza/portfolio/main/images/ai-agent-replay.png)

## Tech Stack

| Part | Built with |
|---|---|
| Web app | Next.js, React, TypeScript, Tailwind CSS |
| Canvas | React Flow |
| Backend | Python, FastAPI |
| Running the agents | LangGraph, Regular chat SSE engine, multi-provider LLM APIs |
| Planning methods | Task decomposition, BMad spec-first planning |
| Connecting to services | MCP, FastMCP |
| Saving progress | Redis |
| Testing | Playwright, pytest |

## What's Next?

- **Model-aware regression estimates.** Supporting every model means very different token usage strategies and pricing per provider, so a single fixed formula isn't enough — a regression model trained across models is needed to predict tokens, cost, and time reliably. During initial testing, we used Claude Opus 5.5, but we decided to support other models such as Gemini, which leads to more inaccurate token estimates and highlights the need for regression models.
- **Smoother handoffs between chat and full runs.** Now that **regular chat** handles smaller updates and quick questions without the overhead of full multi-agent planning, the next step is to continue making it effortless to fully transform agentic coding via CLI into our wrapper. We need to decide when to do a quick update vs. a full agentic workflow.

## Read More

Results from real projects, expected vs. actual cost, how it's built, what broke, and what I learned:

<!-- The page 'Claude Wrapper in Detail: Results and Lessons' sits here. Its text is in ai-agent/details.md -->

**Code:** [github.com/fayedraza/ai-agent-wrapper](https://github.com/fayedraza/ai-agent-wrapper)

**Last updated:** January 2027
