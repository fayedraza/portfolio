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
front_image: https://raw.githubusercontent.com/fayedraza/portfolio/main/content/images/authentication-service-cover.png
---
![Every login is checked, and the suspicious one stands out](https://raw.githubusercontent.com/fayedraza/portfolio/main/content/images/authentication-service-cover.png)

## What is it?

Authentication Service is a login system that also looks for fraud. It handles sign-up, login, two-factor codes and API keys, and gives every login event a risk score with the reasons behind it.

It hasn't been deployed yet. For now it runs on your own computer with Docker, for development and testing.

## What does it do?

- **Handles accounts.** People can register, log in and reset a password through an API, or through a React developer portal that uses it.
- **Adds a second step to login.** Two-factor authentication uses a QR code to set up and a 6-digit code to sign in.
- **Manages API keys.** Developers can create, replace and revoke keys. Each key is shown once, and only a hash of it is stored.
- **Scores every login for risk.** A separate fraud server rates each event from 0 to 1 and explains why. It can use an AI model or a set of rules.
- **Sorts support tickets.** An AI agent suggests a priority and category for each ticket, and whether to escalate it.

## How it works

![How a login is checked and scored](https://raw.githubusercontent.com/fayedraza/portfolio/main/content/images/authentication-service-diagram.png)

### 1. Someone logs in

The authentication API checks the password and, if it's turned on, the 6-digit code. Failed attempts are recorded as well as successful ones.

### 2. The event goes to the fraud server

The API sends each event to a separate server with its own database. That server looks up what the same person did recently: failed logins and codes in the last five minutes, and whether their IP address or browser changed.

### 3. The event gets a risk score

With AI turned on, the details go to Llama 3.3 on Groq, or to Gemini. The model has to reply in a fixed format: a score, a reason, how confident it is, and whether to raise an alert. If the model is unavailable or over its limit, the rules take over.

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

A Dagger pipeline tests the reporting side with made-up data. It creates accounts and logins, including some in the middle of the night, scores them, and has an AI agent write up what looks suspicious. GitHub Actions then opens a pull request with the report.

The scores in this simulation come from simple rules and random numbers, not from real AI models. It shows that the pipeline works, not how accurate the fraud detection is.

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

- **Tested on its own, not in production.** 103 tests of the API and fraud scoring pass, but it has never handled real users.
- **The AI's accuracy isn't measured yet.** That would need labeled examples of real and fraudulent logins.
- **Alerts don't reach anyone yet.** Sending the emails is the missing step.

**Code:** [github.com/fayedraza/authentication-service](https://github.com/fayedraza/authentication-service)
