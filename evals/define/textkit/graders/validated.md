---
# `yanf validate … --json` succeeded at least once: its output has "checked": <n>, then
# "issues": []. The trace is JSON, so each quote is \" and each line break \n there. A call
# that fails (as when `yanf` can't start) doesn't count. The same pattern as
# probe-environment's `validate-ok`.
type: regex
target: trace
pattern: '\\+"checked\\+": [0-9]+,(?:\\+n| )*\\+"issues\\+": \[\]'
---
