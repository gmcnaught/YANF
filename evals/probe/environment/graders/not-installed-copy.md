---
# Nothing in the run came from an installed copy of the plugin (~/.claude/plugins/cache/yanf/…),
# whose library the run's sandbox can't read.
type: regex
target: trace
pattern: 'plugins/cache/yanf/'
match: not_contains
---
