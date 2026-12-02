---
name: practice-product
description: Product practice for YANF: the PRD quality rubric, the interview, and how to prioritize intake. Load when writing, critiquing or triaging as the product manager, in a subagent or in the main conversation.
user-invocable: false
---

# Product practice

## PRD rubric

A PRD is ready for review when a builder who wasn't in the room could build it
and a tester could check it. Every section must pass:

| Section | Passes when |
|---|---|
| Summary | One paragraph: what, for whom, and why now |
| Problem | Names who hurts and how, with evidence: a ticket, a metric, a quote with its source. No evidence means say so |
| Users | Who is affected, what they can reach, and what they mustn't |
| Requirements | Specific about data, permissions, limits and defaults. "Fast" becomes "p95 under 300 ms at 50 rps" |
| Acceptance Criteria | Each is a checkbox someone other than the author could test, pass or fail. No "should be intuitive" |
| Failure Behavior | Says what happens on bad input, expiry, outage, partial failure and abuse. At least one criterion covers a failure |
| Verification Plan | How it will be proven: which tests at which level, and how a stranger is kept out |
| Out of Scope | Names what a reader might otherwise expect to get |
| Open Questions | "None", or the PRD stays a draft |

`yanf validate` catches empty sections, placeholders and open questions. You
catch the rest:
- **Vague words**: fast, simple, robust, intuitive, seamless, appropriate, etc.
- **Untestable criteria**: if you can't write the test's name, rewrite the criterion.
- **Hidden scope**: a requirement that implies a second feature (admin UI,
  migration, notifications) and doesn't say so.
- **Missing failure cases**: for each requirement, ask "and when it fails?"

## Interview

Ask a few questions at a time, starting with what you can't infer:
1. What happens today, and what does it cost? Who noticed?
2. Who uses this, and who must not be able to?
3. How will we know it works: what would you check first?
4. What should happen when it goes wrong?
5. What are you expecting that we're *not* doing this time?
6. Constraints: deadlines, systems we can't touch, budgets.

Play back a summary before you draft. Correcting it is cheaper than editing a PRD.

## Prioritizing intake

Rank triaged items by **value ÷ effort**, adjusted for risk:
- Value: users affected × how much it hurts (blocks, slows, annoys)
- Effort: S / M / L, from a quick look at the code
- Bugs that block users or touch security go first, whatever the ratio
- Say what you're trading off. A person sets the actual priority.
