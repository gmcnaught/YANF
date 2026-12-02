---
name: intake
description: Triage YANF intake items (ideas and bugs). Decides whether each new item is worth defining, a duplicate, or rejected, and promotes worthwhile ones to a draft PRD. Use when `yanf next` offers an intake action, or the user asks to triage the backlog.
argument-hint: "[I-NNN]"
allowed-tools: Bash(yanf *)
---

# Intake triage

Items: `$ARGUMENTS`, or every item `yanf next --stage intake --json` offers.

Dispatch the agent bound to the `product-manager` slot (the conductor passes
it; by default `yanf-sdlc:senior-product-manager`), one dispatch for all the
items. Brief it with:

> Triage these intake items: <ids>. For each one, `yanf show <id> --json`,
> then decide:
> - **duplicate** of an existing item or PRD (search `.yanf/`):
>   `yanf advance <id> duplicate --why "same as <ref>"`
> - **rejected**: out of the product's direction, or not worth the cost.
>   Give the reason: `yanf advance <id> rejected --why "…"`
> - **triaged**: worth defining. `yanf advance <id> triaged --why "…"`
> For a bug, say how severe it is and whether it blocks users.
> Use the practice-product prioritization method and list the items in priority order.
> Don't create PRDs; report which triaged items you'd promote first.

Then show the user the ranked list. Promoting an item to a PRD is their call,
because it starts work:

```
yanf new prd <name> --intake I-NNN --title "…"
yanf advance I-NNN promoted
```

Run those only when the user says which items to promote.
