---
# At least three unchecked acceptance criteria (`- [ ] text` lines).
type: regex
target: { source: file, path: .yanf/prds/exact-totals.md }
pattern: '(?:^- \[ \] [^ \n][^\n]*\n(?:[^\n]*\n)*?){2}^- \[ \] [^ \n]'
flags: m
---
