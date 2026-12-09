---
# PRD rubric row "Verification Plan": How it will be proven: which tests at which level, and how a stranger is kept out
type: llm
focus: { source: file, path: .yanf/prds/exact-totals.md }
---
PASS if the Verification Plan section says how the change will be proven: which tests (what they cover, for example one for each acceptance criterion or each example) and at which level (unit, integration or end to end). The project is a library with no network access, accounts or stored data, so there is no stranger to keep out: the section may say so or leave access out.

FAIL if the PRD file is missing or empty, the Verification Plan section is missing or empty, or it says only that the change "will be tested" or to "add tests" without what the tests cover or without their level. Judge only the Verification Plan section, not the rest of the PRD.
