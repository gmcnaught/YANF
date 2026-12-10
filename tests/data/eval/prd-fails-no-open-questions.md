---
name: slugify
title: Slugify
status: in-review
created: 2026-12-09T16:40:53Z
updated: 2026-12-09T16:52:10Z
approved_by:
approved_at:
intake: I-001
---

# PRD: Slugify

## Summary
Add `slugify(text)` to textkit so the blog's publishing scripts make URL slugs
from post titles instead of authors typing them by hand.

## Problem
Authors type slugs by hand. In the last 200 posts, 31 slugs had a mistake:
capital letters, spaces, a trailing hyphen or an accented letter.

## Users
Developers of the publishing scripts, who import textkit and pass a title
string. Authors and readers only see the URLs.

## Requirements
- `slugify(text)` returns a string of `a-z`, `0-9` and single hyphens.
- Accented letters become their closest ASCII letter; any other character
  that isn't an ASCII letter or digit is a separator.
- Runs of separators become one hyphen; no leading or trailing hyphen.
- Standard library only.

## Acceptance Criteria
- [ ] `slugify("Hello, World!")` returns `"hello-world"`
- [ ] `slugify("  Ünïcode  Café  ")` returns `"unicode-cafe"`
- [ ] `slugify("a -- b")` returns `"a-b"`
- [ ] `slugify("")` and `slugify("!!!")` return `""`
- [ ] `slugify(None)` raises `TypeError`

## Failure Behavior
An empty or all-punctuation title returns `""`. A value that isn't a `str`
raises `TypeError` naming the type it got.

## Verification Plan
Unit tests in `tests/` for each acceptance criterion, run with
`python3 -m unittest discover -s tests -t .`. The function reads only its
argument, so there is no access to control.

## Out of Scope
Unique slugs, a maximum length, transliterating non-Latin scripts, a
command-line tool.

## Open Questions
- Should a slug have a maximum length?
