---
name: plan-from-issue
description: Turn a GitHub issue (or the engineer's request) into a staged plan in docs/plans/<branch>.md and stop for review. Use before any change to app/ or tests/, e.g. "plan issue 47", "plan this change", "start on #47".
---

# Plan from an issue

The plan is the first artifact the engineer reviews. A wrong approach is cheap to fix here and
expensive in a diff, so no code is written until the plan is approved. The `require_plan.py`
hook enforces that for `app/` and `tests/`.

## Steps

1. **Read the request.** For an issue: `gh issue view <number> --json title,body,labels`.
   Requirements are issues labelled `requirement`; their ids live in `tests/requirements.py`.
2. **Read the code it touches**: the clients, factories, page objects and tests of that area,
   and `docs/test-strategy.md` for the risk and the level it is tested at. Reuse what exists.
3. **Create the branch** (`<type>/<short-name>`, e.g. `test/refund-race`) if it does not exist.
4. **Write the plan** to `docs/plans/<branch with "/" replaced by "-">.md` from
   [`plan-template.md`](plan-template.md). Keep facts (from the issue and the code) apart from
   assumptions; every stage names its files, its tests and how it is checked.
5. **Optional second opinion**: if another reviewer model is available, ask it to critique the
   plan and fold in what holds up; note what was rejected and why.
6. **Stop.** Show the plan and wait for the engineer's approval or changes. Do not start stage 1
   in the same turn.

## Rules

- One concern per plan. A second concern is a second branch.
- A new test outside `tests/unit` needs a requirement: name an existing id or propose the issue.
- Say what is deliberately not done (out of scope) so the review can disagree with it.
- When the approved plan turns out wrong during implementation, stop and update the plan first.
