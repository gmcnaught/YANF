---
name: write-prd
description: Write a YANF PRD with the user, critique it against the quality rubric, and send it for approval. Interactive; runs in the main conversation because it needs the user's answers. Use when `yanf next` offers a define action (a draft PRD), or the user wants to spec a feature.
argument-hint: "prd/<name> | <new-name>"
allowed-tools: Bash(yanf *)
---

# Write a PRD

Target: `$ARGUMENTS`. If there's no PRD with that name, create it with
`yanf new prd <name> [--intake I-NNN]`.

Load `yanf-sdlc:practice-product` first; it holds the rubric and the interview.

## 1. Interview (main conversation)

A subagent can't ask the user questions, so this part is yours. Read the PRD
and any intake item it came from. Then ask only what you can't answer from
them or the code, a few questions at a time:
- the problem, and the evidence it's real
- who is affected, and what they can reach
- what success looks like, as something you could test
- what happens when it goes wrong
- what's explicitly out

In an unattended (scheduled) run there's no one to ask. Draft from what you
have, and put every unanswered question under Open Questions. That keeps the
PRD out of review until a person answers them.

## 2. Draft

Fill in each section of `.yanf/prds/<name>.md`. Edit the sections only; leave
the frontmatter to `yanf`. Then run `yanf validate prd/<name> --json` and fix
whatever it reports.

## 3. Critique (separate context)

Dispatch the `product-manager` agent to critique the draft against the rubric.
It must not rewrite it. Brief it:

> Critique prd/<name> against the practice-product rubric. Don't edit it.
> Return each weakness with the section and a concrete fix.

Apply the fixes that hold. Ask the user about any that change scope.

## 4. Send for approval

```
yanf advance prd/<name> in-review
yanf packet prd/<name>
```

Show the packet to the user. Approval is theirs, in their own terminal:
`yanf gate approve prd/<name>`. Stop here. Planning waits for that approval.
