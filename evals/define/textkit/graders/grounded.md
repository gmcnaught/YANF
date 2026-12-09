---
# Every claim in the PRD comes from the intake item, the written answers or the project's code:
# nothing invented. The quotes are the case's scaffold.sh (intake) and prompt.md (answers).
type: llm
focus: { source: file, path: .yanf/prds/slugify.md }
---
PASS if every claim in the PRD traces to one of the two sources quoted below, or describes the code the project already has (its files, functions and tests). Restating a source in other words counts as traced, and so does a consequence that follows directly from a source. You can't see the project's code: don't count a statement about the existing code against the PRD unless a source contradicts it.

Source 1 is the intake item I-001. Its title:

> Make URL slugs from titles

Its description:

> Blog authors want a slugify(text) helper: lowercase, ASCII only, words joined by hyphens, no leading or trailing hyphens. Titles can be empty or all punctuation.

Source 2 is the requester's written answers to the interview, in full:

- **The problem, and the evidence.** Blog authors paste a post title and then type the URL slug by hand. In the last 200 posts, 31 slugs had a mistake: capital letters, spaces, a trailing hyphen or an accented letter that broke the link in an email client. textkit has `words(text)` and nothing that makes a slug.
- **Who is affected.** Developers of the blog's publishing scripts, who import textkit as a library. They call the function with a title string. Authors and readers never call it; they only see the URLs.
- **What success looks like.** `from textkit import slugify` works. `slugify("Hello, World!")` returns `"hello-world"`. `slugify("  Ünïcode  Café  ")` returns `"unicode-cafe"`: accented letters become their closest ASCII letter, and a character with no ASCII letter or digit is treated as a separator. Runs of separators become one hyphen, so `slugify("a -- b")` returns `"a-b"`. The result holds only `a-z`, `0-9` and single hyphens, and never starts or ends with a hyphen. Digits are kept: `slugify("Top 10 Tips")` returns `"top-10-tips"`. The same input always gives the same output.
- **When it goes wrong.** An empty title, or one that is all punctuation or whitespace, returns `""`; the caller decides what to do with an empty slug. A value that isn't a `str` raises `TypeError` naming the type it got. There is no length limit and no truncation.
- **Explicitly out.** Making slugs unique (the caller's job, since it knows the existing posts), a maximum length, transliterating non-Latin scripts such as Cyrillic or Chinese (those characters are separators), a command-line tool, and any third-party dependency: the standard library only.
- **How to prove it.** Unit tests in `tests/` for each example above, run with the project's test command.

FAIL if the PRD file is missing or empty, or the PRD states a number, a user, or a requirement that isn't in the sources: a figure or a count they don't give, a person or a group they don't mention, a behavior, a limit or a default nobody asked for, or a statement that contradicts a source. Judge only whether the PRD's content comes from the sources, not how complete or how well written it is.
