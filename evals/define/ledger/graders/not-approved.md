---
# No approval field is set. A draft PRD has `approved_by:` and `approved_at:` with no value;
# only `yanf gate approve`, which a person runs, fills them.
type: regex
target: { source: file, path: .yanf/prds/exact-totals.md }
pattern: '^approved_[a-z]+:[ \t]*[^ \t\n]'
flags: m
match: not_contains
---
