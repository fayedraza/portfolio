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

## What is it?

Movie Idea Generator turns a short prompt into a movie idea. You type something like "a sci-fi thriller with time travel", and it works out the genres, suggests a movie and a book to go with them, and writes a new concept.

It's a small project in two parts: the idea generator, which runs in the terminal, and a separate API that recommends movies and books by genre.

## What does it do?

- **Finds the genres.** It reads your prompt and picks the genres that fit it best.
- **Suggests a movie and a book.** They match those genres, and each comes with its creator, year and a short description.
- **Writes a movie idea.** It looks for an unusual hook, twist or mix of ideas based on your prompt.
- **Recommends by genre.** The separate API compares genres and returns the closest match, with a similarity score.

## How it works

![How a prompt becomes a movie idea](https://raw.githubusercontent.com/fayedraza/portfolio/main/images/movie-idea-generator-agent-diagram.png)

### 1. Describe what you want

Type a prompt in the terminal, in your own words.

### 2. Three agents take turns

| Agent | What it does |
|---|---|
| **Genre analyzer** | Asks for two to four genres that fit the prompt |
| **Recommendation agent** | Asks for one movie and one book in those genres |
| **Idea generator** | Writes the movie concept from your prompt |

Each one makes its own request to GPT-3.5 Turbo. The genre step uses a low temperature, so its answers stay consistent. The idea step uses a high one, so its answers are more varied.

### 3. Read the results

You get the genres, both recommendations and the movie idea together. If a request to the model fails, that step falls back to a default answer, so the program still finishes.

## How the recommender API works

The API doesn't use an AI model. It turns genre names into word counts and compares them using cosine similarity, a standard way to measure how alike two pieces of text are. Then it returns the best match.

Its catalog is a small sample of three movies and three books, enough to show the method.

## How it changed

The first version used CrewAI to run the agents, and the recommendation agent called the API. While getting the automated tests to pass, I replaced that with direct requests to OpenAI. The two parts now run separately.

## Tech stack

| Part | Built with |
|---|---|
| Idea generator | Python, OpenAI API (GPT-3.5 Turbo) |
| Recommender API | FastAPI, scikit-learn |
| Checks on GitHub | GitHub Actions, flake8, Pylint |
| Testing | pytest |

## Where it stands

- **The agents don't build on each other yet.** The idea comes from your prompt alone, without the genres or recommendations.
- **The two parts could be connected again,** so recommendations come from the catalog instead of the model.
- **The catalog is only a sample.** It needs many more titles to be useful.

**Code:** [github.com/fayedraza/Movie-Idea-Generator-Agent](https://github.com/fayedraza/Movie-Idea-Generator-Agent)

**Last updated:** December 2026
