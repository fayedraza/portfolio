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
manage_subpages: true
---
![Photo by [Zulfugar Karimov](https://unsplash.com/@zulfugarkarimov) on [Unsplash](https://unsplash.com/photos/facebook-login-screen-with-username-and-password-fields-2_rlRMukZO4)](https://raw.githubusercontent.com/fayedraza/portfolio/main/images/authentication-service-cover.jpg)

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

An AI model or a set of rules scores the event from 0 to 1 and gives a reason. The rules add points for warning signs such as repeated failed logins or a new IP address. The AI model looks for the same signs.

### 4. High scores raise an alert

A score of 0.7 or more opens an alert. More high-risk events from the same person within five minutes join that alert instead of opening new ones. Emails aren't sent yet: the server only logs that it would have sent one.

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

**Last updated:** December 2026

## Read more

How the fraud scoring works, why I used BAML and Dagger, and what the simulation pipeline does:

<!-- The page 'Authentication Service in Detail: Fraud Logic, BAML and Dagger' sits here. Its text is in authentication-service/details.md -->
