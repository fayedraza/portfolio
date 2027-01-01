---
key: movie-idea-generator-agent
name: Movie Idea Generator
icon: 🎬
summary: Turns a short prompt into a movie idea with AI agents, plus an API that recommends movies and books by genre.
status: Past
dates:
  start: "2025-03-09"
  end: "2025-04-08"
language: Python
topics: [AI agents]
github: https://github.com/fayedraza/Movie-Idea-Generator-Agent
front_image: https://raw.githubusercontent.com/fayedraza/portfolio/main/images/movie-idea-generator-agent-cover.jpg
---
![Photo by [The Maker Jess](https://unsplash.com/@themakerjess) on [Unsplash](https://unsplash.com/photos/a-black-and-white-movie-clapper-on-a-white-background-33LxhLSWQx0)](https://raw.githubusercontent.com/fayedraza/portfolio/main/images/movie-idea-generator-agent-cover.jpg)

## What Is It?

Movie Idea Generator turns a short prompt into a movie idea. You enter something like "a sci-fi thriller with time travel," and it identifies the genres, suggests a movie and a book to go with them, and writes a new concept.

It's a small project in two parts: the idea generator, which is built as a terminal app, and a separate API that recommends movies and books by genre.

## What Does It Do?

- **Finds the genres.** It reads your prompt and picks the genres that fit it best.
- **Suggests a movie and a book.** They match those genres, with each title, creator, and year printed in the terminal (and a short description included in the structured output).
- **Writes a movie idea.** It looks for an unusual hook, twist, or mix of ideas based on your prompt.
- **Recommends by genre.** The separate API compares genres and returns the closest match with a similarity score.

## How It Works?

![How a prompt moves through the three sequential agents and how the separate Recommender API works](https://raw.githubusercontent.com/fayedraza/portfolio/main/images/movie-idea-generator-agent-diagram.png)

### 1. Describe What You Want

Enter a prompt in the terminal in your own words.

### 2. Three Agents Take Turns

| Agent | What it does |
|---|---|
| **Genre analyzer** | Asks for two to four genres that fit the prompt |
| **Recommendation agent** | Asks for one movie and one book in those genres |
| **Idea generator** | Writes the movie concept from your prompt |

Each agent makes its own request to GPT-3.5 Turbo. The genre step uses a low temperature, so its answers stay consistent. The idea step uses a high temperature, so its answers are more varied.

### 3. Read the Results

You get the genres, both recommendations, and the movie idea together. If a request to the model fails, that step falls back to a default answer so the workflow still finishes.

## How the Recommender API Works?

The API doesn't use an AI model. It turns genre names into word counts, compares each requested genre against each item's genres using cosine similarity (a standard way to measure how alike two pieces of text are), and sums the best matches to pick the closest title.

Its catalog is a small sample of three movies and three books, enough to show the method.

## Example Walkthrough

![Illustrative walkthrough of a prompt through the three agents and a sample Recommender API call](https://raw.githubusercontent.com/fayedraza/portfolio/main/images/movie-idea-generator-agent-example.png)

## How It Changed?

The first version used CrewAI to run the agents, and the recommendation agent called the API. While getting the automated tests to pass, I replaced that with direct requests to OpenAI. The two parts now run separately.

## Tech Stack

| Part | Built with |
|---|---|
| Idea generator | Python, OpenAI API (GPT-3.5 Turbo) |
| Recommender API | FastAPI, scikit-learn |
| Checks on GitHub | GitHub Actions, flake8, Pylint |
| Testing | pytest |

## Where It Stands?

- **The catalog is only a sample.** It needs many more titles to be useful.
- **The CLI needs a few fixes to run live.** The test suite passes with mocked OpenAI calls, but the terminal app currently has a few runtime gaps: the API-key check never returns True (so the CLI exits early), the config imports an untracked secrets file while the package metadata still lists CrewAI instead of OpenAI, and the genre prompt asks for a JSON array while requesting JSON object output.

**Code:** [github.com/fayedraza/Movie-Idea-Generator-Agent](https://github.com/fayedraza/Movie-Idea-Generator-Agent)

**Last updated:** April 2025
