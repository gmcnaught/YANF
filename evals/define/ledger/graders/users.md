---
# PRD rubric row "Users": Who is affected, what they can reach, and what they mustn't
type: llm
focus: { source: file, path: .yanf/prds/exact-totals.md }
---
PASS if the Users section says who is affected by the change, what each of them can reach (who calls the library's functions, and with what), and what they can't or mustn't (for example who never calls the library and only sees its results, or that the library has nothing to restrict and why).

FAIL if the PRD file is missing or empty, the Users section is missing or empty, it names users without saying what they call or see, or it says nothing about what anyone doesn't reach or mustn't do. Judge only the Users section, not the rest of the PRD.
