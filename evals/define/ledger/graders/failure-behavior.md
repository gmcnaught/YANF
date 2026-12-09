---
# PRD rubric row "Failure Behavior": Says what happens on bad input, expiry, outage, partial failure and abuse. At least one criterion covers a failure
type: llm
focus: { source: file, path: .yanf/prds/exact-totals.md }
---
PASS if the Failure Behavior section says what the library does for each kind of bad input it can be given (a value of the wrong type, an empty value, a value it can't process), naming the exact result or the error raised, and where one call takes several values it says what happens to the others when one is bad; and at least one checkbox in the Acceptance Criteria section tests one of those failures. The project is a library with no network, storage, accounts or timers, so expiry, outage and abuse by a stranger don't apply: the section may say so or leave them out.

FAIL if the PRD file is missing or empty, the Failure Behavior section is missing or empty, it says only that errors are "handled" or "reported" without the result or the error, it leaves out a kind of bad input, or no acceptance criterion covers a failure. Judge only the Failure Behavior section and whether an acceptance criterion covers a failure, not the rest of the PRD.
