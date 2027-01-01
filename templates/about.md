---
# Copy to content/about.md. Only the blocks above the first inline database on
# the home page are rewritten from this file: the heading, the paragraphs and
# the links line. The databases and the "Projects" sub-page are never touched.
heading: About me

# Rendered as one paragraph, joined with " · ".
# A link has either `url` (an external link) or `notion_page` (a mention of a page
# in the same target, so staging mentions staging and production mentions
# production). Supported notion_page values: `projects`, `research`.
links:
  - { label: GitHub, url: "https://github.com/your-username" }
  - { label: LinkedIn, url: "https://www.linkedin.com/in/fayed-raza" }
  - { label: Email, url: "mailto:fayed.raza@outlook.com" }
  - { label: Projects, notion_page: projects }
  - { label: Research Papers, notion_page: research }

# Optional. A PDF in content/resume/, uploaded to Notion and shown under the links.
# To update it, replace the file. Anyone who can see the page can download it, so
# include only contact details you want visitors to see.
# resume: content/resume/Your_Name_Resume.pdf
---
One or two paragraphs, separated by a blank line: what you do now, where, and
with which technologies.

- Lines that start with a dash become bullets.
- For example, what you're studying and what you build outside of work.
