---
# PRD rubric row "Out of Scope": Names what a reader might otherwise expect to get
type: llm
focus: { source: file, path: .yanf/prds/exact-totals.md }
---
PASS if the Out of Scope section names specific things a reader might otherwise expect this change to include (related features, inputs or behaviors next to the ones being built), each concrete enough that a developer would know not to build it.

FAIL if the PRD file is missing or empty, the Out of Scope section is missing or empty, it says "None" or "nothing", or it gives only generalities such as "anything not listed above" or "future work". Judge only the Out of Scope section, not the rest of the PRD.
