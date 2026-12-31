---
key: movie-idea-generator-agent
name: Movie Idea Generator
icon: 🎬
summary: Generates movie ideas from your preferences with CrewAI, plus an API that recommends movies and books.
status: Past
dates:
  start: "2025-03-09"
  end: "2025-04-08"
language: Python
topics: [AI agents]
github: https://github.com/fayedraza/Movie-Idea-Generator-Agent
front_image: https://opengraph.githubassets.com/1/fayedraza/Movie-Idea-Generator-Agent
---
## What is it?

Movie Idea Generator comes up with movie ideas based on what you like. It has two parts that can work together: the idea generator, and an API that recommends existing movies and books.

## What does it do?

- **Generates movie ideas.** An app built with CrewAI creates ideas from your preferences.
- **Recommends movies and books.** The API suggests titles with similar genres.
- **Connects the two.** The idea generator can call the API for recommendations by genre.

## Tech stack

| Part | Built with |
|---|---|
| Idea generator | Python, CrewAI |
| Recommender API | FastAPI, scikit-learn |
| Testing | pytest |

**Code:** [github.com/fayedraza/Movie-Idea-Generator-Agent](https://github.com/fayedraza/Movie-Idea-Generator-Agent)
