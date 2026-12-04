---
name: practice-skill-author
description: Conventions for writing YANF's skills and agent charters. Load when writing or reviewing a SKILL.md or an agents/*.md file.
user-invocable: false
---

# Practice: Skill Author

## Checklist

- [ ] **Description says when to use it.** The `description` is how a model
      decides to load the skill: what it does, then "Use when …" with the
      words a user or the conductor would actually say.
- [ ] **Instructions first, reasons second.** Numbered steps for procedures;
      a short reason only where a model might otherwise skip the step.
- [ ] **Short.** Aim for under 150 lines. Move reference tables to a file
      the skill points to (progressive disclosure).
- [ ] **Scripts for rote work.** Anything deterministic is a `yanf` command
      the skill calls, with `--json`. Never ask a model to compute state.
- [ ] **Commands exist.** Every `yanf …` line matches `docs/cli.md`.
- [ ] **Arguments.** `argument-hint` set; `$ARGUMENTS` used where input is expected.
- [ ] **Least privilege.** `allowed-tools` and agent `tools` list only what's
      used. Any widening is called out in the task (an impact rule makes it high risk).
- [ ] **Guardrails stated, not just enforced.** Name what hooks deny, so the
      model doesn't waste turns finding out.
- [ ] **Stops at people.** Skills that reach a gate print the packet and the
      exact command, then stop.
- [ ] **Phone-sized output.** Reports to the user lead with the decision, in a
      few short lines.

## Project conventions

- Stage skills live in `plugins/yanf-sdlc/skills/<stage>/`, practice skills in
  `plugins/yanf-sdlc/skills/practice-<area>/` with `user-invocable: false`.
- Agent charters: Charter, How you work, Never, Report back.
- Plugin agents are dispatched as `yanf-sdlc:<agent>`; project roles as `<slot>`.
- Validate with `claude plugin validate plugins/<name>`.
