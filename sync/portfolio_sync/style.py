"""Deterministic grammar and writing-style validation for portfolio content/."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .content import ABOUT_PATH, CAREER_PATH, Content

# Minor words kept lowercase in Title Case unless first, last, or after a colon/dash/number.
MINOR_WORDS = frozenset({
    "a", "an", "and", "as", "at", "but", "by", "for", "from", "in", "into",
    "nor", "of", "on", "onto", "or", "over", "per", "the", "to", "up",
    "via", "vs", "vs.", "with",
})

# Headings beginning with these interrogative words must end with '?'.
QUESTION_STARTERS = frozenset({
    "what", "what's", "why", "how", "where", "when", "who", "which",
})

# Technical/brand names whose capitalization is intentional and preserved in headings.
KNOWN_TECH_TERMS = frozenset({
    "vLLM", "iOS", "macOS", "iPadOS", "FastAPI", "FastMCP", "PySpark", "LangGraph",
    "GitHub", "GitOps", "SQLAlchemy", "PagedAttention", "OpenAI", "CrewAI", "BMad",
    "Next.js", "scikit-learn", "Playwright", "ChatGPT", "JavaScript", "TypeScript",
    "gRPC", "arXiv", "LaTeX", "pytest", "flake8", "Pylint", "LLMs", "APIs", "CoW",
    "CI/CD", "I/O", "Q/A", "K/V", "S3", "GPT-3.5",
})

# Words that begin a clause or modifier rather than a parallel item in an A, B and C series.
_CLAUSE_STARTERS = frozenset({
    "i", "i'm", "i've", "i'd", "i'll", "we", "we're", "we've", "we'd", "we'll",
    "you", "you're", "you've", "you'd", "you'll", "he", "he's", "she", "she's",
    "they", "they're", "they've", "they'd", "it", "it's", "this", "that", "these",
    "those", "there", "there's", "here", "here's", "where", "when", "while", "if",
    "unless", "until", "because", "since", "although", "though", "so", "then", "but",
    "and", "or", "nor",
    "yet", "which", "who", "whose", "whom", "with", "without", "for", "from", "into",
    "onto", "after", "before", "during", "under", "over", "between", "through",
    "across", "about", "around", "by", "at", "on", "in", "to", "as", "like", "such",
    "even", "only", "just", "still", "also", "not", "no", "never", "always", "often",
    "sometimes", "usually", "already", "soon", "now", "mostly", "especially",
    "each", "every", "some", "many", "most", "all", "none", "either", "neither",
    "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "more", "less", "few", "several", "other", "another",
    "labeled", "called", "named", "based", "known", "marked", "toggle",
})

_AUXILIARY_VERBS = frozenset({
    "is", "are", "was", "were", "am", "be", "been", "being",
    "has", "have", "had", "do", "does", "did",
    "will", "would", "can", "could", "should", "shall", "may", "might", "must",
    "isn't", "aren't", "wasn't", "weren't", "hasn't", "haven't", "hadn't",
    "don't", "doesn't", "didn't", "won't", "wouldn't", "can't", "couldn't", "shouldn't",
})

_INTRO_TAIL_WORDS = frozenset({
    "now", "however", "instead", "today", "then", "there", "here", "first", "next",
    "still", "also", "finally", "overall", "meanwhile", "otherwise", "therefore",
    "similarly", "specifically", "notably", "typically", "normally", "usually",
    "currently", "previously", "recently", "alternatively", "consequently",
    "importantly", "additionally", "example", "instance", "short", "practice",
    "general", "particular", "addition", "contrast", "result", "default", "front",
    "time", "project", "run", "runs", "far", "hand", "start", "end",
})

_HEADING_RE = re.compile(r"^(#{2,3})\s+(.+?)\s*$")
_FENCE_RE = re.compile(r"^\s*```")
_HTML_COMMENT_RE = re.compile(r"^\s*<!--.*-->\s*$")
_TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$")
_INLINE_CODE_RE = re.compile(r"`[^`]+`")
_INLINE_MATH_RE = re.compile(r"\$[^$\n]+\$")
_IMAGE_RE = re.compile(r"!\[(.*?)\]\(([^)]+)\)")
_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
_UNSPLASH_CREDIT_RE = re.compile(
    r"Photo by \[[^\]]+\]\(https://unsplash\.com/@[^)]+\) on \[Unsplash\]\(https://unsplash\.com/[^)]+\)"
)
_ORDINAL_OR_NUM_RE = re.compile(r"^\d+(?:st|nd|rd|th)?[.:]?$", re.I)
_SPLIT_TOKEN_RE = re.compile(r"(`[^`]+`|\S+)")
_OXFORD_CANDIDATE_RE = re.compile(
    r"(?P<prev>[A-Za-z][A-Za-z0-9'/-]*),\s+(?P<mid>[A-Za-z][A-Za-z0-9'/-]*(?:\s+[A-Za-z][A-Za-z0-9'/-]*){0,2})\s+(?P<conj>and|or)\s+(?P<after>[A-Za-z][A-Za-z0-9'/-]*)"
)
_SPACE_BEFORE_PUNCT_RE = re.compile(r"(?<=\S) +([,.;?!])(?=\s|$)")
_DOUBLE_SPACE_RE = re.compile(r"(?<=\S)  +(?=\S)")


@dataclass(frozen=True)
class StyleIssue:
    source: str
    rule: str
    message: str
    line: int | None = None

    def format(self) -> str:
        loc = f"{self.source}:{self.line}" if self.line is not None else self.source
        return f"{loc}: [{self.rule}] {self.message}"


# ----------------------------------------------------------------- Title Case
def _is_preserved_word(word: str) -> bool:
    if word in KNOWN_TECH_TERMS:
        return True
    # Pure acronyms (AI, BAML, ACID, KV, GPU, LLM, LLMs, APIs, CI/CD, I/O)
    letters = [c for c in word if c.isalpha()]
    if len(letters) >= 2 and all(c.isupper() for c in letters):
        return True
    # Acronyms with plural 's' (LLMs, APIs, GPUs, PRs)
    if len(word) >= 3 and word.endswith("s") and word[:-1].isupper():
        return True
    # Internal uppercase letters (vLLM, FastMCP, PySpark, BMad, GitHub, iOS)
    if any(c.isupper() for c in word[1:]):
        return True
    return False


def _title_case_part(part: str, *, force_cap: bool) -> str:
    if not part or not any(c.isalpha() for c in part):
        return part
    if _is_preserved_word(part):
        return part
    lower = part.lower()
    if not force_cap and lower in MINOR_WORDS:
        return lower
    # Capitalize the first alphabetic character, preserving contractions like What's, I'd, It's.
    for i, ch in enumerate(part):
        if ch.isalpha():
            return part[:i] + ch.upper() + part[i + 1:].lower()
    return part


def _title_case_word(word: str, *, is_boundary: bool) -> str:
    # Strip surrounding punctuation while preserving it in place.
    m = re.match(r"^([^A-Za-z0-9`]*)(.+?)([^A-Za-z0-9`]*)$", word)
    if not m:
        return word
    lead, core, trail = m.groups()
    if _ORDINAL_OR_NUM_RE.match(core):
        return word
    if _is_preserved_word(core):
        return word
    # Handle slash-separated words like "Batch/Streaming" or "Rule/Scoring"
    if "/" in core and core not in KNOWN_TECH_TERMS:
        parts = core.split("/")
        converted = "/".join(
            _title_case_word(p, is_boundary=True) if p else "" for p in parts
        )
        return f"{lead}{converted}{trail}"
    # Handle hyphenated words like "High-Level", "Copy-on-Write", "Teaching-Assistant"
    if "-" in core and core not in KNOWN_TECH_TERMS:
        parts = core.split("-")
        out = []
        for idx, sub in enumerate(parts):
            sub_boundary = (idx == 0 and is_boundary) or idx == 0 or idx == len(parts) - 1
            out.append(_title_case_part(sub, force_cap=sub_boundary))
        return f"{lead}{'-'.join(out)}{trail}"
    # Special case: "vs." keeps its trailing period as part of minor-word check
    if core.lower() == "vs" and trail.startswith("."):
        return f"{lead}{'Vs' if is_boundary else 'vs'}{trail}"
    return f"{lead}{_title_case_part(core, force_cap=is_boundary)}{trail}"


def expected_title_case(heading: str) -> str:
    """Return the Title Case form of a Markdown heading (preserving code spans & acronyms)."""
    tokens = _SPLIT_TOKEN_RE.findall(heading)
    if not tokens:
        return heading

    # Identify indices of actual word tokens (not pure symbols/numbers/code).
    word_indices: list[int] = []
    for i, tok in enumerate(tokens):
        if tok.startswith("`") and tok.endswith("`"):
            continue
        if _ORDINAL_OR_NUM_RE.match(tok):
            continue
        if any(c.isalpha() for c in tok):
            word_indices.append(i)

    if not word_indices:
        return heading

    first_word_idx = word_indices[0]
    last_word_idx = word_indices[-1]
    result = list(tokens)

    for i, tok in enumerate(tokens):
        if i not in word_indices:
            continue
        prev_tok = tokens[i - 1] if i > 0 else ""
        after_break = (
            prev_tok in (":", "—", "–", "-")
            or prev_tok.endswith(":")
            or bool(_ORDINAL_OR_NUM_RE.match(prev_tok))
        )
        is_boundary = i == first_word_idx or i == last_word_idx or after_break
        result[i] = _title_case_word(tok, is_boundary=is_boundary)

    return " ".join(result)


def check_heading(heading: str, source: str, line: int | None = None) -> list[StyleIssue]:
    issues: list[StyleIssue] = []
    expected = expected_title_case(heading)
    if expected != heading:
        issues.append(
            StyleIssue(
                source=source,
                line=line,
                rule="title-case-heading",
                message=f"heading '{heading}' should use Title Case: '{expected}'",
            )
        )
    # Check interrogative headings for trailing '?'
    tokens = _SPLIT_TOKEN_RE.findall(heading)
    first_alpha = next(
        (
            re.sub(r"^[^A-Za-z]+|[^A-Za-z']+$", "", t).lower()
            for t in tokens
            if not (t.startswith("`") and t.endswith("`"))
            and not _ORDINAL_OR_NUM_RE.match(t)
            and any(c.isalpha() for c in t)
        ),
        "",
    )
    if first_alpha in QUESTION_STARTERS and not heading.rstrip().endswith("?"):
        issues.append(
            StyleIssue(
                source=source,
                line=line,
                rule="question-heading-mark",
                message=f"question heading '{heading}' should end with '?'",
            )
        )
    return issues


# ----------------------------------------------------------- Prose sanitation
def _strip_markdown_non_prose(text: str) -> str:
    """Replace code spans, math, and link URLs while keeping visible link/alt text."""
    s = _INLINE_CODE_RE.sub("CODE", text)
    s = _INLINE_MATH_RE.sub("MATH", s)
    # For images, keep alt text (which is rendered as a Notion caption) and drop the URL.
    s = _IMAGE_RE.sub(lambda m: m.group(1), s)
    # For links, keep anchor text and drop the URL.
    s = _LINK_RE.sub(lambda m: m.group(1), s)
    # Remove bold/italic markers so "**A**, **B** and **C**" can be inspected cleanly.
    s = s.replace("**", "").replace("__", "")
    return s


# --------------------------------------------------------------- Oxford comma
def check_oxford_comma_text(text: str, source: str, line: int | None = None) -> list[StyleIssue]:
    """High-precision check for missing Oxford (serial) commas in 3+ item lists."""
    issues: list[StyleIssue] = []
    # Skip photo attribution captions and pure citations (e.g. "Author, A., ... & Last").
    if "Photo by " in text and " on Unsplash" in text:
        return issues
    if text.lstrip().startswith(">"):
        return issues

    prose = _strip_markdown_non_prose(text)
    for match in _OXFORD_CANDIDATE_RE.finditer(prose):
        prev = match.group("prev").strip()
        mid = match.group("mid").strip()
        conj = match.group("conj")
        after = match.group("after").strip()

        # Find the surrounding clause before this comma and the tail right after `after`.
        prefix_chunk = re.split(r"[.;:!?()\n—–]", prose[: match.start()])[-1]
        before = (prefix_chunk + prev).strip()
        tail_chunk = re.split(r"[.;:!?()\n—–]", prose[match.end() :])[0]

        mid_words = [w.lower().strip("'") for w in mid.split()]
        if not mid_words:
            continue
        # Reject clause starters and auxiliary verbs inside the middle segment.
        if mid_words[0] in _CLAUSE_STARTERS:
            continue
        if any(w in _AUXILIARY_VERBS for w in mid_words):
            continue
        # Reject multi-word participial modifiers after a comma, e.g.
        # "in LLM serving, eliminating memory fragmentation and enabling ..."
        if len(mid_words) >= 2 and mid_words[0].endswith("ing") and (
            not prev.lower().endswith("ing") or after.lower().endswith("ing")
        ):
            continue
        # Reject nested compound items inside a larger comma-separated list or parenthetical, e.g.
        # "LLM layer, optional repo and custom-file context, side-by-side diff review, ..., and GitHub push"
        # "works out the genres, suggests a movie and a book to go with them, and writes a new concept"
        if re.search(r",\s+(?:and|or)\b", tail_chunk):
            continue
        if "," in tail_chunk:
            words_before_comma = tail_chunk.split(",", 1)[0].split()
            if len(words_before_comma) <= 4:
                continue

        before_words = [w.lower().strip("\"'") for w in re.findall(r"[A-Za-z0-9']+", before)]
        if not before_words:
            continue
        # Reject introductory phrases like "For now, ..." or "In this project, ..."
        if before_words[-1] in _INTRO_TAIL_WORDS and len(before_words) <= 4:
            continue
        # Reject single-comma adverbial/subordinate clauses like "When AI is turned on, ..."
        # or "After choosing X, ..." — only when the comma directly closes that intro clause.
        has_earlier_comma = "," in before
        if not has_earlier_comma:
            if len(before_words) == 1 and before_words[0] in _CLAUSE_STARTERS:
                continue
            first_b = before_words[0]
            if first_b in {
                "if", "when", "while", "after", "before", "because", "since",
                "although", "though", "unless", "until", "once", "whether",
            } and len(before_words) <= 6:
                continue
            if mid_words[0] in {"a", "an", "the"} and len(mid_words) >= 3:
                continue
            if before_words[-1] in {"it", "them", "that", "this", "me", "you", "us", "him", "her"}:
                continue
            if after.lower() in {"so", "then", "yet", "still"}:
                continue

        snippet = f"{prev}, {mid} {conj} {after}"
        issues.append(
            StyleIssue(
                source=source,
                line=line,
                rule="oxford-comma",
                message=f"use an Oxford comma before '{conj}' in '{snippet}'",
            )
        )
    return issues


# ------------------------------------------------------------ Bold formatting
def check_bold_formatting(text: str, source: str, line: int | None = None) -> list[StyleIssue]:
    issues: list[StyleIssue] = []
    # Strip inline code and math so ** inside code/math is ignored.
    cleaned = _INLINE_CODE_RE.sub(lambda m: " " * len(m.group(0)), text)
    cleaned = _INLINE_MATH_RE.sub(lambda m: " " * len(m.group(0)), cleaned)

    positions = [m.start() for m in re.finditer(r"\*\*", cleaned)]
    for idx in range(0, len(positions) - 1, 2):
        start = positions[idx]
        end = positions[idx + 1]
        inner = cleaned[start + 2:end]
        # Split-word bolding: letter right before opening ** (e.g. "a**gentic workflow**")
        if start > 0 and cleaned[start - 1].isalnum():
            issues.append(
                StyleIssue(
                    source=source,
                    line=line,
                    rule="bold-formatting",
                    message=f"split-word bolding near '{cleaned[max(0, start - 5):end + 2]}'",
                )
            )
        # Leading or trailing spaces inside **...**
        if inner and (inner[0] == " " or inner[-1] == " "):
            issues.append(
                StyleIssue(
                    source=source,
                    line=line,
                    rule="bold-formatting",
                    message=f"remove spaces inside bold markers in '**{inner}**'",
                )
            )
    return issues


# ---------------------------------------------------- Whitespace & punctuation
def check_whitespace_and_punctuation(text: str, source: str, line: int | None = None) -> list[StyleIssue]:
    issues: list[StyleIssue] = []
    if text != text.rstrip(" \t"):
        issues.append(
            StyleIssue(
                source=source,
                line=line,
                rule="trailing-whitespace",
                message="remove trailing whitespace",
            )
        )
    stripped = text.strip()
    if not stripped or stripped.startswith("|") or _HTML_COMMENT_RE.match(stripped):
        return issues

    prose = _INLINE_CODE_RE.sub("CODE", stripped)
    prose = _INLINE_MATH_RE.sub("MATH", prose)
    prose = _LINK_RE.sub(lambda m: m.group(1), prose)

    if _DOUBLE_SPACE_RE.search(prose):
        issues.append(
            StyleIssue(
                source=source,
                line=line,
                rule="double-space",
                message="avoid repeated spaces in prose",
            )
        )
    m = _SPACE_BEFORE_PUNCT_RE.search(prose)
    if m:
        issues.append(
            StyleIssue(
                source=source,
                line=line,
                rule="punctuation-spacing",
                message=f"remove space before '{m.group(1)}'",
            )
        )
    return issues


def check_table_header_cell(cell: str, source: str, line: int | None = None) -> list[StyleIssue]:
    """Validate that a Markdown table column header uses Title Case and '?' on question starters."""
    cleaned = cell.strip()
    if not cleaned:
        return []
    issues: list[StyleIssue] = []
    expected = expected_title_case(cleaned)
    if expected != cleaned:
        issues.append(
            StyleIssue(
                source=source,
                line=line,
                rule="title-case-table-header",
                message=f"table column header '{cleaned}' should use Title Case: '{expected}'",
            )
        )
    tokens = _SPLIT_TOKEN_RE.findall(cleaned)
    first_alpha = next(
        (
            re.sub(r"^[^A-Za-z]+|[^A-Za-z']+$", "", t).lower()
            for t in tokens
            if not (t.startswith("`") and t.endswith("`"))
            and not _ORDINAL_OR_NUM_RE.match(t)
            and any(c.isalpha() for c in t)
        ),
        "",
    )
    if first_alpha in QUESTION_STARTERS and not cleaned.rstrip().endswith("?"):
        issues.append(
            StyleIssue(
                source=source,
                line=line,
                rule="question-table-header-mark",
                message=f"question table column header '{cleaned}' should end with '?'",
            )
        )
    return issues


# ----------------------------------------------------------- Markdown document
def check_markdown_body(body: str, source: str, *, is_project: bool = False) -> list[StyleIssue]:
    issues: list[StyleIssue] = []
    in_fence = False
    read_more_line: int | None = None
    code_line: int | None = None
    updated_line: int | None = None
    lines = body.splitlines()

    for idx, raw_line in enumerate(lines):
        lineno = idx + 1
        if _FENCE_RE.match(raw_line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue

        issues.extend(check_whitespace_and_punctuation(raw_line, source, lineno))

        stripped = raw_line.strip()
        if not stripped or _HTML_COMMENT_RE.match(stripped) or _TABLE_SEP_RE.match(stripped):
            continue

        hm = _HEADING_RE.match(stripped)
        if hm:
            heading_text = hm.group(2).strip()
            issues.extend(check_heading(heading_text, source, lineno))
            issues.extend(check_oxford_comma_text(heading_text, source, lineno))
            if heading_text.casefold() == "read more":
                read_more_line = lineno
            continue

        if is_project:
            if stripped.startswith("**Code:**"):
                code_line = lineno
            elif stripped.startswith("**Last updated:**"):
                updated_line = lineno
            img = _IMAGE_RE.fullmatch(stripped)
            if img and ("unsplash" in img.group(1).lower() or "unsplash.com" in img.group(2).lower()):
                if not _UNSPLASH_CREDIT_RE.search(img.group(1)):
                    issues.append(
                        StyleIssue(
                            source=source,
                            line=lineno,
                            rule="unsplash-attribution",
                            message=(
                                "Unsplash image caption must follow "
                                "'Photo by [Author](https://unsplash.com/@handle) on [Unsplash](https://unsplash.com/photos/...)'"
                            ),
                        )
                    )

        issues.extend(check_bold_formatting(raw_line, source, lineno))
        # Check table headers (Title Case) and Oxford commas on prose, bullets, captions, and table cells.
        if stripped.startswith("|") and stripped.endswith("|"):
            is_table_header = idx + 1 < len(lines) and bool(_TABLE_SEP_RE.match(lines[idx + 1].strip()))
            for cell in stripped.strip("|").split("|"):
                cell_text = cell.strip()
                if is_table_header:
                    issues.extend(check_table_header_cell(cell_text, source, lineno))
                issues.extend(check_oxford_comma_text(cell_text, source, lineno))
        else:
            issues.extend(check_oxford_comma_text(raw_line, source, lineno))

    if is_project:
        if read_more_line is not None and code_line is not None and read_more_line > code_line:
            issues.append(
                StyleIssue(
                    source=source,
                    line=read_more_line,
                    rule="project-footer-order",
                    message="'## Read More' must appear before '**Code:**'",
                )
            )
        if read_more_line is not None and updated_line is not None and read_more_line > updated_line:
            issues.append(
                StyleIssue(
                    source=source,
                    line=read_more_line,
                    rule="project-footer-order",
                    message="'## Read More' must appear before '**Last updated:**'",
                )
            )
        if code_line is not None and updated_line is not None and code_line > updated_line:
            issues.append(
                StyleIssue(
                    source=source,
                    line=code_line,
                    rule="project-footer-order",
                    message="'**Code:**' must appear before '**Last updated:**'",
                )
            )

    return issues


def validate_style(content: Content) -> list[str]:
    """Validate grammar and writing-style rules across all loaded portfolio content."""
    issues: list[StyleIssue] = []

    if content.about:
        issues.extend(check_heading(content.about.heading, ABOUT_PATH))
        issues.extend(check_oxford_comma_text(content.about.heading, ABOUT_PATH))
        for para in content.about.paragraphs:
            issues.extend(check_bold_formatting(para, ABOUT_PATH))
            issues.extend(check_whitespace_and_punctuation(para, ABOUT_PATH))
            issues.extend(check_oxford_comma_text(para, ABOUT_PATH))

    for p in content.projects.values():
        issues.extend(check_oxford_comma_text(p.name, p.source))
        issues.extend(check_bold_formatting(p.summary, p.source))
        issues.extend(check_whitespace_and_punctuation(p.summary, p.source))
        issues.extend(check_oxford_comma_text(p.summary, p.source))
        issues.extend(check_markdown_body(p.body, p.source, is_project=True))
        for sub in p.subpages:
            issues.extend(check_oxford_comma_text(sub.title, sub.source))
            issues.extend(check_markdown_body(sub.body, sub.source, is_project=False))

    for r in content.research.values():
        issues.extend(check_oxford_comma_text(r.title, r.source))
        if r.summary:
            issues.extend(check_bold_formatting(r.summary, r.source))
            issues.extend(check_whitespace_and_punctuation(r.summary, r.source))
            issues.extend(check_oxford_comma_text(r.summary, r.source))
        issues.extend(check_markdown_body(r.body, r.source, is_project=False))

    for c in content.career.values():
        where = f"{CAREER_PATH} '{c.key}'"
        issues.extend(check_oxford_comma_text(c.name, where))
        if c.highlights:
            issues.extend(check_bold_formatting(c.highlights, where))
            issues.extend(check_whitespace_and_punctuation(c.highlights, where))
            issues.extend(check_oxford_comma_text(c.highlights, where))

    return [issue.format() for issue in issues]
