# Habits for working with YANF

YANF works best when people spend their time on direction and judgment and
agents spend theirs on execution. These habits are adapted from Clare
Liguori's *The Ten Principles of the Frontier Engineer* (AWS, re:Invent
2026). Each one is paired with what you do and what YANF does so that the
habit is the easy path.

| # | Habit | What you do | What YANF does |
|---|---|---|---|
| 1 | **Specify, then verify; don't type** | Write intent precisely: who can reach what, what happens when things fail, how to prove it works | The PRD contract requires testable acceptance criteria, failure behavior and a verification plan. `yanf validate` rejects vague PRDs; the product-manager role asks until the gaps are filled |
| 2 | **Hand over whole tasks, then step away** | Hand over a whole task with its checks; run several in parallel; look at results, not progress | Build runs implement → test → fix in one go and stops only at a verify report. `yanf inbox` is the single list of what needs you. Notifications arrive only at gates or when something is blocked |
| 3 | **Prepare the codebase for agents** | Keep READMEs, architecture notes and module boundaries current; in a large codebase, prepare one module at a time | `yanf readiness` scores a repo (docs, tests, build speed, error-message quality, boundaries) and lists fixes. Tasks carry a `scope`, and a hook asks before an agent edits outside it |
| 4 | **Give agents a fast feedback loop** | Make every check you'd run yourself runnable by an agent: lint, tests, launching the app, browser checks | `[feedback]` in `yanf.toml` declares those commands; `yanf check` runs them and returns short failure summaries. Builds can't report done without a passing `yanf check`. Readiness tracks how long the loop takes |
| 5 | **Spend effort on direction** | Spend your time on the PRD and contracts between services; break work into small, written tasks before building | Plan stage produces small tasks with written requirements. When two designs both look right, `variants = N` builds both and a `decision` artifact compares them on evidence |
| 6 | **Treat code as disposable; keep the edge tests** | Prototype freely, throw away what's wrong, protect the tests at the system's edges | A `contract` artifact records end-to-end and load tests that outlive rewrites; verify always runs them. `yanf discard` drops a task branch and its records cleanly. A `discovery` profile builds a prototype before the PRD |
| 7 | **Own what ships; review what matters** | Let an AI reviewer take the first pass; spend your review on design, effects on other systems and security boundaries | The reviewer role checks correctness, security and common bugs first. The pull request opens with a review guide pointing you at design and boundary decisions. A `watch` stage monitors after merge and opens a fix task if something breaks |
| 8 | **Trust limits, not the agent** | Grant only the files, tools, network and credentials a task needs, so you don't have to watch | Each role declares its tools; a deny always wins. Scheduled sessions run on allowlists. Tasks are rated on impact × likelihood: high-risk work adds human approval before build and before release; high impact requires a way to limit damage (flag, staged rollout), high likelihood requires more verification |
| 9 | **Use agents for more than code** | Drafting design docs, investigations, status, on-call notes, documentation: give context, let it draft, review | The PM loop produces standups, digests and grooming proposals. As building speeds up, approvals become the bottleneck, so gates come with short approval packets you can decide on quickly |
| 10 | **Keep tuning the setup** | Treat instructions as never finished; when a new model arrives, remove workarounds it no longer needs | `yanf tune` lists the project's rules (`.claude/rules/`) with each rule's age and the review findings in its area, and flags candidates to remove. `/yanf-sdlc:learn` turns repeated review findings into a rules pull request and proposes removing the flagged rules; you merge it or close it. The fixture comparisons show whether a rule still helps. A `maintenance` profile lets scheduled agents fix bugs and clean up debt in the background |

## Expectations

- **The first weeks feel slower.** Readiness work, writing PRDs properly and
  setting up the feedback loop come first. The payoff comes after that.
- **Your job shifts to direction and checking results.** If you're
  re-prompting and hand-testing between every step, a habit is missing; check
  `yanf readiness` and `[feedback]`.
- **Protect your attention.** `yanf inbox` is the only place you need to look.
  If something isn't there, it doesn't need you yet.

## A typical day

1. **Morning:** read the digest. Run `yanf inbox`: approve or send back PRDs,
   review pull requests using their review guides.
2. **Direction work:** write or refine one or two PRDs with the
   product-manager role. Ask for variants when a design is contested.
3. **Hand off:** `/yanf:run` on approved work. Several tasks build in
   parallel.
4. **Weekly:** `yanf readiness` and `yanf tune`, which lists `.claude/rules/`
   with age and findings in each rule's area and flags candidates to remove.
   Then `/yanf-sdlc:learn` in the main conversation: it turns repeated review
   findings into a rules pull request and proposes removing the flagged
   rules. Review that pull request like any other.
