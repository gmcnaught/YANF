---
# The PRD's status is in-review. `yanf advance` validates a PRD as it would be in the
# new status, so this also means it passed `yanf validate`'s content rules.
type: regex
target: { source: file, path: .yanf/prds/exact-totals.md }
pattern: '^-{3}\n(?:[a-z_]+:[^\n]*\n)*status: in-review\n'
---
