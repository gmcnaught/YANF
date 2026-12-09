---
# At least three unchecked acceptance criteria (`- [ ] text` lines).
type: regex
target: { source: file, path: .yanf/prds/slugify.md }
pattern: '(?:^- \[ \] [^ \n][^\n]*\n(?:[^\n]*\n)*?){2}^- \[ \] [^ \n]'
flags: m
---
