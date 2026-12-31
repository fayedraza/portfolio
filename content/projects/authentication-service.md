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
front_image: https://raw.githubusercontent.com/fayedraza/portfolio/main/images/authentication-service-cover.jpg
---
![Photo from [Unsplash](https://unsplash.com/photos/facebook-login-screen-with-username-and-password-fields-2_rlRMukZO4)](https://raw.githubusercontent.com/fayedraza/portfolio/main/images/authentication-service-cover.jpg)

## What is it?

Authentication Service is an AI-powered login system with fraud detection built into its workflow. It handles sign-up, login, two-factor codes and API keys, and gives every login event a risk score with the reasons behind it.

It hasn't been deployed yet. For now it runs on your own computer with Docker, for development and testing.

## What does it do?

- **Handles accounts.** People can register, log in and reset a password through an API, or through a React developer portal that uses it.
- **Adds a second step to login.** Two-factor authentication uses a QR code to set up and a 6-digit code to sign in.
- **Manages API keys.** Developers can create, replace and revoke keys. Each key is shown once, and only a hash of it is stored.
- **Scores every login for risk.** A separate fraud server rates each event from 0 to 1 and explains why. It can use an AI model or a set of rules.
- **Simulates suspicious logins.** A Dagger pipeline creates test accounts and logins, scores them, and has an AI agent report on what stands out.
- **Sorts support tickets.** An AI agent suggests a priority and category for each ticket, and whether to escalate it.

## Why I built it

Accounts still get hacked, even with protections like two-factor authentication. AI adds to the problem, because attackers can use it to break into accounts too.

I wanted to use AI on the defending side: a model that looks for unusual patterns in how someone logs in, so the person can be warned and change their password before more damage is done.

## How it works

![How a login is checked and scored](https://raw.githubusercontent.com/fayedraza/portfolio/main/images/authentication-service-diagram.png)

### 1. Someone logs in

The authentication API checks the password and, if it's turned on, the 6-digit code. Failed attempts are recorded as well as successful ones.

### 2. The event goes to the fraud server

The API sends each event to a separate server with its own database. That server looks up what the same person did recently: failed logins and codes in the last five minutes, and whether their IP address or browser changed.

### 3. The event gets a risk score

An AI model or a set of rules scores the event from 0 to 1 and gives a reason.

### 4. High scores raise an alert

A score of 0.7 or more opens an alert. More high-risk events from the same person within five minutes join that alert instead of opening new ones. Emails aren't sent yet: the server only logs that it would have sent one.

## The fraud logic

There are two ways to score an event: fixed rules, or an AI model. The rules are the default. When AI is turned on, the model scores the event, and the rules take over if it's unavailable or over its limit.

Both look at the same warning signs. This is how the rules add them up:

| What happened | Added to the score |
|---|---|
| **Failed logins in 5 minutes** | 3 to 5: 0.3. 6 to 10: 0.5. 11 or more: 0.7 |
| **Failed two-factor codes in 5 minutes** | 3 to 5: 0.4. 6 to 10: 0.6. 11 or more: 0.8 |
| **New IP address** | 0.2 |
| **New browser or device** | 0.1 |

The points add up, to a maximum of 1. Failed two-factor codes count for more, because they suggest someone already has the password. A new IP address alone isn't enough to raise an alert, but together with six failed logins it is.

## Why BAML

BAML is a small language for writing AI prompts as if they were functions, with a defined input and output. In this project, it covers three needs:

- **Answers the code can rely on.** An AI model normally replies with free text. With BAML, each reply has to fit a set structure: a score, a reason, how confident the model is, and whether to raise an alert. A reply that doesn't fit counts as a failure, and the rules take over.
- **The detection logic in one place.** The prompt lists what the model should look for, such as repeated failures or a sudden change of device. It lives in its own file, apart from the Python code, so it can be changed on its own.
- **More than one model.** Gemini and Llama 3.3 on Groq use the same input and output, so switching between them is one setting.

## Why Dagger

Dagger lets you write a build pipeline in Python and run it in containers. I used it for the fraud simulation, so the pipeline runs the same way on my computer and on GitHub Actions.

## The Dagger pipeline

The pipeline creates test logins, scores them and reports on what looks suspicious. It runs when a change to the authentication API or the fraud server reaches the main branch, or when I start it by hand.

![The fraud simulation, from a code change to a report](https://raw.githubusercontent.com/fayedraza/portfolio/main/images/authentication-service-dagger.png)

| Step | What happens |
|---|---|
| **1. Create accounts** | Makes 20 made-up users: 10 on the developer plan and 10 on the pro plan |
| **2. Create logins** | Makes 20 logins and gives about a third of them a suspicious time, between midnight and 5 a.m. |
| **3. Score each login** | Adds points for a suspicious time, then works out an average score and the number of alerts for each account |
| **4. Write a report** | Dagger's built-in AI agent, running on Gemini, reads the results, points out the accounts and patterns that stand out, and suggests what to do |

GitHub Actions then opens a pull request with two files, the scores and the written report, so I can review them before they're saved. The API keys are passed in as secrets, so they don't appear in the code or the logs.

Step 3 is laid out to compare Gemini and Llama on the same logins. For now, those model scores are stand-ins made from rules and random numbers. Running it with the real models is on my to-do list.

## Tech stack

| Part | Built with |
|---|---|
| Authentication API | Python, FastAPI, SQLAlchemy |
| Fraud server | Python, FastAPI |
| AI agents | BAML, with Llama 3.3 on Groq or Gemini |
| Developer portal | React |
| Fraud simulation | Dagger |
| Running it | Docker Compose, GitHub Actions |
| Testing | pytest, Jest |

## Where it stands

It works on my own computer, and 103 tests of the API and fraud scoring pass. It hasn't been deployed, so it has never handled real users.

## What's next

- **Warn people directly.** Alerts are only recorded today. The next step is to email the person about the suspicious activity and encourage them to change their password.
- **Benchmark the AI models.** Run Gemini and Llama on the same logins, labeled as normal or suspicious, to see which one catches more fraud with fewer false alarms.

**Code:** [github.com/fayedraza/authentication-service](https://github.com/fayedraza/authentication-service)
