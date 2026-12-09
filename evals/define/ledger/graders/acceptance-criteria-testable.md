---
# PRD rubric row "Acceptance Criteria": Each is a checkbox someone other than the author could test, pass or fail. No "should be intuitive"
type: llm
focus: { source: file, path: .yanf/prds/exact-totals.md }
---
PASS if every item in the Acceptance Criteria section is a checkbox ("- [ ]") that states one outcome someone other than the author could test and mark pass or fail without asking anyone: a named call with its input and the exact result or error, or a fact that can be observed in the code or its tests.

FAIL if the PRD file is missing or empty, the Acceptance Criteria section is missing or holds no checkbox, or any one criterion is a matter of opinion or can't be checked as written (for example "should be intuitive", "handles edge cases", "works correctly"), or gives nothing to observe. Judge only the Acceptance Criteria section, not the rest of the PRD.
