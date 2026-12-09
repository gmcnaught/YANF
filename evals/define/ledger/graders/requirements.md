---
# PRD rubric row "Requirements": Specific about data, permissions, limits and defaults. "Fast" becomes "p95 under 300 ms at 50 rps"
type: llm
focus: { source: file, path: .yanf/prds/exact-totals.md }
---
PASS if the Requirements section is specific about data (the type and form of each input and of each result), limits (the allowed characters or values, length, precision or rounding, or a statement that there is no limit), defaults, and permissions where any apply, so that two developers working from it alone would write functions that return the same results. Each quality is given as a value or an exact behavior, not as an adjective.

FAIL if the PRD file is missing or empty, the Requirements section is missing or empty, a requirement rests on a vague word (fast, simple, robust, intuitive, seamless, appropriate, correct, properly) with no value or example that pins it down, or the type of an input or of a result, or a limit, is left for the developer to guess. Judge only the Requirements section, not the rest of the PRD.
