---
title: "Authentication Service in Detail: Fraud Logic, BAML and Dagger"
---
**One login, one score, and a reason for it.**

Here's how the service decides that a login looks suspicious, the tools I chose for it, and how I simulate fraud to try it out.

## The Fraud Logic

There are two ways to score an event: fixed rules, or an AI model. The rules are the default. When AI is turned on, the model scores the event, and the rules take over if it's unavailable or over its limit.

Both look at the same warning signs. This is how we add the scores up for regular rules:

| What happened? | Added to the score |
|---|---|
| **Failed logins in 5 minutes** | 3 to 5: 0.3. 6 to 10: 0.5. 11 or more: 0.7 |
| **Failed two-factor codes in 5 minutes** | 3 to 5: 0.4. 6 to 10: 0.6. 11 or more: 0.8 |
| **New IP address** | 0.2 |
| **New browser or device** | 0.1 |

The points add up, to a maximum of 1. Failed two-factor codes count for more, because they suggest someone already has the password. A new IP address alone isn't enough to raise an alert, but together with six failed logins it is.

## Why BAML?

BAML is a small language for writing AI prompts as if they were functions, with a defined input and output. In this project, it covers three needs:

- **Answers the code can rely on.** An AI model normally replies with free text. With BAML, each reply has to fit a set structure: a score, a reason, how confident the model is, and whether to raise an alert. A reply that doesn't fit counts as a failure, and the rules take over.
- **The detection logic in one place.** The prompt lists what the model should look for, such as repeated failures or a sudden change of device. It lives in its own file, apart from the Python code, so it can be changed on its own.
- **More than one model.** Gemini and Llama 3.3 on Groq use the same input and output, so switching between them is one setting.

## Why Dagger?

Dagger lets you write a build pipeline in Python and run it in containers. I used it for the fraud simulation, so the pipeline runs the same way on my computer and on GitHub Actions.

## The Dagger Pipeline

The pipeline creates test logins, scores them and reports on what looks suspicious. It runs when a change to the authentication API or the fraud server reaches the main branch, or when I start it by hand.

![The fraud simulation, from a code change to a report](https://raw.githubusercontent.com/fayedraza/portfolio/main/images/authentication-service-dagger.png)

| Step | What happens |
|---|---|
| **1. Create accounts** | Makes 20 made-up users: 10 on the developer plan and 10 on the pro plan |
| **2. Create logins** | Makes 20 logins and gives about a third of them a suspicious time, between midnight and 5 a.m. |
| **3. Score each login** | Adds points for a suspicious time, then works out an average score and the number of alerts for each account |
| **4. Write a report** | Dagger's built-in AI agent, running on Gemini, reads the results, points out the accounts and patterns that stand out, and suggests what to do |

GitHub Actions then opens a pull request with two files, the scores and the written report, so I can review them before they're saved. The API keys are passed in as secrets, so they don't appear in the code or the logs.

Step 3 is laid out to compare Gemini and Llama on the same logins. For now, those model scores are stand-ins made from rules and random numbers. Running it with the real models is on my to-do list. I need a stronger rule/scoring system that can be used across all models in uniform which would need additional research into this.
