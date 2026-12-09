---
# Open Questions says None: the written answers were enough, and nothing was left for a person.
type: regex
target: { source: file, path: .yanf/prds/exact-totals.md }
pattern: '^## Open Questions[ \t]*\n(?:<!--[^\n]*-->\n)?\n*[Nn]one\.?[ \t]*$'
flags: m
---
