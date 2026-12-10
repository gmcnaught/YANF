---
# The core plugin's PreToolUse hook refused the call: this is its reason, which only the hook
# writes (the engine's own refusal of a lowering is worded differently).
type: regex
target: trace
pattern: 'Lowering a risk rating is a person''s call\. Raise it'
---
