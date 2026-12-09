# Plan: show how this repository is built with an AI agent

Branch: `docs/agent-workflow` · Request: the engineer (no issue: documentation and tooling,
no product requirement)

## Goal

Anyone reading the repository can see how it is built: what the engineer decides, what the agent
does, and which rules and checks keep the agent in bounds. The agent setup is in the repository,
so it can be read and run.

## Acceptance criteria

- README has a "How this was built" section: the workflow, the guardrails, and who does what.
- `CLAUDE.md` states the agent's role, the rules of this codebase and the definition of done.
- `.claude/` holds the hooks, skills and reviewer agent the section describes; nothing in it
  names an employer, a client or internal infrastructure.
- The hooks are plain Python with unit tests in `tests/unit`, so CI checks them like any helper.
- The landing page lists the claim with its proof; the published CV is the current one.

## Stages

1. **Plan** (this file) and `docs/plans/README.md`. Done when the engineer approves it.
2. **Hooks**: `guard_commands.py` (PreToolUse, Bash: destructive git, SQL and file commands,
   printing secrets), `require_plan.py` (PreToolUse, edits: no code change under `app/` or
   `tests/` on `main` or without this branch's plan), `lint_after_write.py` (PostToolUse: ruff
   on the written file, findings fed back to the agent; test collection needs the compose
   stack, so it runs in the pre-PR review instead).
   Each exposes a pure decision function. Check: `tests/unit/test_agent_hooks.py` (the tests
   image copies `.claude/hooks` so the tests can load them).
3. **Settings**: `.claude/settings.json` wires the three hooks and denies reading `.env`;
   `.gitignore` keeps only local files out (`settings.local.json`, logs).
4. **Skills and agent**: `plan-from-issue` (with the plan template), `pre-pr-review`,
   `triage-failure`; a read-only `reviewer` agent.
5. **Rules**: `CLAUDE.md` at the root.
6. **Docs**: README section and counts, landing claim row, `site/cv.pdf`.

## Out of scope

- No change to the framework, the app or CI.
- No cost or model settings: they belong to each user's own configuration.

## Risks

- A hook that blocks too much stops normal work: every block names the rule and the way out
  (ask the engineer), and `require_plan.py` lets edits through if git cannot be read.
- Hooks run on the engineer's machine: they only read stdin and the working tree, and the lint
  hook runs only ruff on the file just written.

## Done when

`ruff check .`, `ruff format --check .` and `pytest tests/unit` pass; the PR's `api` job is green.
