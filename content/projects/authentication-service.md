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

With AI turned on, the details go to Gemini, or to Llama 3.3 on Groq. BAML defines what the model is asked to look for, such as repeated failures or a sudden change of device. It also checks that each reply has the right structure: a score, a reason, how confident the model is, and whether to raise an alert. If the model is unavailable or over its limit, the rules take over.

### 4. High scores raise an alert

A score of 0.7 or more opens an alert. More high-risk events from the same person within five minutes join that alert instead of opening new ones. Emails aren't sent yet: the server only logs that it would have sent one.

## How the rules score a login

| What happened | Added to the score |
|---|---|
| **Failed logins in 5 minutes** | 3 to 5: 0.3. 6 to 10: 0.5. 11 or more: 0.7 |
| **Failed two-factor codes in 5 minutes** | 3 to 5: 0.4. 6 to 10: 0.6. 11 or more: 0.8 |
| **New IP address** | 0.2 |
| **New browser or device** | 0.1 |

The points add up, to a maximum of 1. Failed two-factor codes count for more, because they suggest someone already has the password.

## Simulating fraud

A Dagger pipeline creates accounts and logins, including suspicious ones in the middle of the night, and scores each one. An AI agent then writes up the accounts and patterns that stand out, and GitHub Actions opens a pull request with the report.

The report is laid out to benchmark Gemini and Llama side by side on the same logins. For now, those model scores are stand-ins made from rules and random numbers. Running it with the real models is on my to-do list.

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
