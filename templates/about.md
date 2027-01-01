---
# Copy to content/about.md. Only the blocks above the first inline database on
# the home page are rewritten from this file: the heading, the paragraphs and
# the links line. The databases and the "Projects" sub-page are never touched.
heading: About me

# Rendered as one paragraph, joined with " · ".
# A link has either `url` (an external link) or `notion_page` (a mention of a page
# in the same target, so staging mentions staging and production mentions
# production). The only notion_page value supported now is `projects`.
links:
  - { label: GitHub, url: "https://github.com/your-username" }
  - { label: LinkedIn, url: "https://www.linkedin.com/in/fayed-raza" }
  - { label: Email, url: "mailto:fayed.raza@outlook.com" }
  - { label: Projects, notion_page: projects }
---
First paragraph: what you do now, where, and with which technologies.

Second paragraph: what you're studying or working toward, and what you build
outside of work.
