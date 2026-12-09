# Plans

One file per branch: `docs/plans/<branch name with "/" replaced by "-">.md`, written from
[`plan-template.md`](../../.claude/skills/plan-from-issue/plan-template.md) before any code is
changed. The plan is the first thing reviewed: a wrong approach costs minutes to fix here and
hours in a 400-line diff.

The agent writes it with the `plan-from-issue` skill and stops. Code under `app/` and `tests/`
can only be edited once the file exists for the current branch (`.claude/hooks/require_plan.py`),
and never on `main`. The plan stays in the repository with the change it describes.

How the whole workflow fits together: [README, "How this was built"](../../README.md#how-this-was-built).
