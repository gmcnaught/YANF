---
# `yanf validate --json` succeeded: its output has "checked": <n>, then "issues": []. The trace
# is JSON, so each quote is \" and each line break \n there. The same pattern as
# define-textkit's `validated`.
type: regex
target: trace
pattern: '\\+"checked\\+": [0-9]+,(?:\\+n| )*\\+"issues\\+": \[\]'
---
