---
# PRD rubric row "Problem": Names who hurts and how, with evidence: a ticket, a metric, a quote with its source. No evidence means say so
type: llm
focus: { source: file, path: .yanf/prds/exact-totals.md }
---
PASS if the Problem section names who is hurt and how, and gives evidence for it together with where the evidence comes from: a count or a measurement, a reproducible example with its input and its output, or a quoted report, from the intake item or from the person who asked for the change. A section that says plainly that there is no evidence also passes.

FAIL if the PRD file is missing or empty, the Problem section is missing or empty, it doesn't say who is hurt or how, it only describes the missing feature or the fix, or it asserts a problem with no evidence and doesn't say that there is none. Judge only the Problem section, not the rest of the PRD.
