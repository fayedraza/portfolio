---
title: "Claude Wrapper in Detail: Results and Lessons"
---
**Four apps. One control tower. Something new broke every time.**

Here's what I built with AI Agent Wrapper, what went wrong along the way, and what each app taught me.

<!-- The table of contents sits here in Notion. -->

## Results

Each project was planned, written, and pushed to GitHub with AI Agent Wrapper, in this order. The code is as the agents wrote it, problems included.

| Order | Project | What I Asked For? | What Went Wrong? | How It Stands? |
|---|---|---|---|---|
| 1st | [teaching-assistant](https://github.com/fayedraza/teaching-assistant) | Grade student work, with a person approving each grade | The first run left no app behind. The next one passed its tests, but grading crashed | **Partly works.** 145 tests pass, but grading needs its AI model updated |
| 2nd | [research-assistant](https://github.com/fayedraza/research-assistant) | Answer questions from a set of papers, with citations | A file it needs was held back from GitHub | **Doesn't start** |
| 3rd | [pokemon-cards-scalper-detector](https://github.com/fayedraza/pokemon-cards-scalper-detector) | Score how likely each card in a Pokémon set is to be scalped | An agent went ahead without my answer, and one estimate was 64 times too low | **Works.** 151 tests pass, and it scores real sets |
| 4th | [home-search](https://github.com/fayedraza/home-search) | A front page for a home search site. Then, to test adding a feature to an existing app, rent search | The app worked, but a small setup mistake stopped its automated tests from running | **Works.** Rent search was added in a second run, and all 58 tests pass now that the setup is fixed |

## Expected vs. Actual: Tokens, Cost, and Time

I've started checking the estimates against real runs. These are nine completed runs, each with the estimate formula the app used at the time. I changed the formula after run 7. Each cell shows **expected → actual**.

| Run | Formula | Agents | Tokens | Cost | Time |
|---|---|---|---|---|---|
| 1* | Earlier | 8 | 564K → 390K | $4.96 → $3.85 | 22 → 18 min |
| 2* | Earlier | 8 | 677K → 482K | $5.54 → $4.95 | 24 → 24 min |
| 3 | Earlier | 11 | 992K → 827K | $7.44 → $6.48 | 22 → 22 min |
| 4* | Earlier | 10 | 824K → 1,106K | $6.64 → $7.76 | 25 → 30 min |
| 5* | Earlier | 9 | 754K → 546K | $6.30 → $5.19 | 16 → 17 min |
| 6* | Earlier | 6 | 386K → 193K | $3.48 → $2.10 | 11 → 9 min |
| 7* | Earlier | 8 | 661K → 274K | $5.16 → $2.23 | 15 → 7 min |
| 8* | Today's | 9 | 701K → 993K | $4.66 → $7.03 | 16 → 30 min |
| 9 | Today's | 8 | 699K → 868K | $4.48 → $4.38 | 13 → 12 min |

Runs marked * had a token estimate that was off by more than 25%. The misses in runs 1 to 7 are why I changed the formula. Run 3 looks close, but only because one agent's missing tool calls were hidden by estimates that were too high for others.

### After Changing the Formula

This is how many of runs 1 to 7 (the runs from before the formula change) come within 25% of the actual figure:

|  | Formula at the Time | Today's Formula |
|---|---|---|
| Tokens | 1 of 7 | 6 of 7 |
| Cost | 4 of 7 | 6 of 7 |
| Time | 5 of 7 | 6 of 7 |

Run 7, a small addition to an existing project, is the one that's still well off.

### What the New Runs Showed?

Runs 8 and 9 built the pipeline that keeps this page up to date. The formula hadn't seen them before, so they're its first real test. Both used more tokens than expected: 42% more in run 8 and 24% more in run 9. Only 10 of their 17 agents came within 1.5 times of the actual figure. In the runs used to tune the formula, it was 50 of 61.

- **Tool calls used more than the formula allows.** It adds the same amount for every research agent. The two agents that read Notion made 14 and 13 tool calls, and went over by 147K and 189K tokens.
- **Answering an agent's questions isn't counted.** Each answer sends its conversation again. The two agents that stopped most often for my answers used 2.2 and 2.6 times their estimates.
- **Agents that write code vary a lot.** The formula expects about the same from each one. In run 8, one wrote 57K tokens and another wrote 9K.

**How to read this:** for runs 1 to 7, the expected figures are recalculated from the recorded runs, so they may differ slightly from what the app showed. For runs 8 and 9, they're the estimates the app made. Actual tokens were recorded. Actual cost is worked out from them at Claude Opus 5.5 prices, and actual time from each agent's working time, without waiting for my answers.

## How It's Built?

![How the frontend, FastAPI backend, Agentic workflow, Regular chat, MCP tools, Redis, and model providers fit together](https://raw.githubusercontent.com/fayedraza/portfolio/main/images/ai-agent-architecture-diagram.png)

Five decisions shaped it most:

- **One control tower.** A single orchestrator decides when each agent starts. Agents never start or direct each other, so there is one place to look when something goes wrong.
- **Progress is saved before the next agent starts.** An agent that depends on another waits until that one's result is stored. A run can be reopened, and an unfinished one resumed from the agents that finished.
- **Agents propose, the app writes.** Agents never edit project files or run Git. They reply with complete files, and the app writes and pushes only what the person confirmed.
- **Two modes sharing one safe pipeline.** Toggling between **Agentic Workflow** and **Regular Chat** lets smaller updates and quick questions skip full decomposition and spec planning while still reusing the same pluggable LLM layer, optional repo and custom-file context, side-by-side diff review, secret scan, and GitHub push.
- **Established planning methods.** Beyond basic task decomposition, the app supports structured framework methods like **BMad** — drafting an editable spec with stories, acceptance criteria, and capabilities before planning the agents. Because BMad already provides a familiar planning pattern and team-of-agents pattern, the app acts more like **BMad as an Interface**, making runs visual, predictable, and far more useful on real projects.

## What Broke?

I tested AI Agent Wrapper by building real projects with it, one after another. Each one showed me something new to fix, and most of these problems got past every automated test first.

### 1st: Teaching-Assistant

- **A finished run left no app behind.** All six agents reported success, but the code was only in their replies: no new files, and nothing on GitHub. I had never planned for that step. Agents now give complete files, which you review before the app writes them.
- **The tests passed, but grading would crash.** The generated code relied on an AI model that had been retired. Its tests used a stand-in for the AI service, so they never touched the broken part. Agents are now told which model works today, and to test the code that calls outside services.

### 2nd: Research-Assistant

- **The pushed app couldn't start.** The app's safety check mistook a harmless line of code for a password and held back a file the project needed. Holding it back was reasonable. Doing it quietly was the real bug, because nothing said so next to the push button. Now any file left out is named right there, and that false alarm is gone.

### 3rd: Pokemon-Cards-Scalper-Detector

- **An agent went ahead without an answer.** It asked me to decide on its draft, and I asked to see the draft first. It took that as an answer and carried on with its own choice. Now you can ask for something without deciding, and the app holds the agent until you do decide.
- **An estimate was 64 times too low.** A research agent was estimated at about 6,000 tokens and used about 408,000. The estimate ignored tool calls, and each one sends the whole conversation again. I reworked the estimates using 19 real runs, and the tables above show the estimates before and after. The part for tool calls still rests on only two agents, so I trust it least.
- **The canvas lost its lines during the run.** The lines between agents flickered away with live updates. The tests had looked before and after an update, never during one. This is fixed.

### 4th: Home-Search

- **The app worked, but its automated tests couldn't run.** My fix for the first project's grading problem suited Python projects but not this JavaScript one, so the testing tools wouldn't install. I've corrected home-search, and fixed the instructions in AI Agent Wrapper that caused it.
- **Adding a feature worked.** In a second run, I asked for rent search on top of the existing app. The agents built on what was there, and the tests grew from 32 to 58.

The [full post-mortems](https://github.com/fayedraza/ai-agent-wrapper/blob/main/docs/post-mortems.md) cover the cause of each, why it wasn't caught, and what changed.

## What I Learned?

- **Passing tests don't mean it works.** Tests written alongside the code share its mistakes. Start the app and use it.
- **A safety check has to be seen.** If it acts quietly, it becomes the next bug.
- **A request isn't a yes.** If a person has to decide, the app should enforce that, not just ask the agent to wait.
- **Check estimates against real runs,** and again when agents start working differently.
- **A fix can cause the next problem.** Try it on a different kind of project from the one that prompted it.

### What Surprised Me the Most?

How many tokens tool calls use. I assumed writing code would use the most. Instead, one research agent used about 408,000, mostly from resending its conversation with every tool call.

### What I'd Do Differently?

I'd treat token estimation as a prediction problem from the start. Today it's a fixed formula, based on 19 real runs on a single model, and it doesn't learn from new ones. It's weakest on tool calls, because it's hard to know in advance how many an agent will make.

Now that AI Agent Wrapper supports **all models (we first only used it with Claude)**, a fixed formula breaks down even faster: different models have very different token usage strategies (reasoning tokens, verbosity, caching, and how aggressively they call tools), which directly affects both token volume and final price. I'd record every run from day one and train a **regression model** to predict tokens, cost, and time across models — using features like the chosen model, tool calls, questions, and files an agent handles. It would predict a likely range instead of a single number, and I'd keep it only if it beat the formula on new runs.

## What's Next?

- **Take a heavier look at regression models for multi-model estimates.** Supporting all models means each provider uses tokens differently and prices them differently. Collecting runs across providers and training a model-aware regression model is essential for accurate token, cost, and time predictions.
- **Refine the Agentic workflow vs. Regular chat handoff.** Adding the toggle between **agentic workflow** and **regular chat** gave smaller updates and quick questions a dedicated, lightweight path without the overhead of full task decomposition or **BMad** planning; next is making it effortless to hand off a chat session into a multi-agent run when a quick fix grows larger.
- **Benchmark more runs across models and frameworks.** Every run in the tables above used Claude Opus 5.5 (later smaller updates used Gemini 2.5 Flash); next is gathering real run data across other models and BMad spec-first runs to see where cost and quality diverge.
- **Make the choice of tools more dependable,** by doing more runs on different kinds of projects to see what works and what doesn't:
  - **Trusted servers first.** The app already offers only companies' official MCP servers. I want to check that it reliably picks the best one for the task.
  - **A custom server when there's no trusted one.** The app already builds one with FastMCP around the service's API. I want to confirm that it does so whenever it should, and only then.
  - **A free option when a service is costly.** This would be new: warn when a service costs money, and offer a free API instead if there is one.
