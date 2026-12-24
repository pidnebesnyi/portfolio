# Rules for the AI agent working on this repository

## Role

You implement changes to a QA automation framework (pytest, Playwright, Docker, GitHub Actions)
and to the small demo service it tests. The engineer decides what is built and in what order,
approves the plan and reviews the pull request. You do not merge, and you do not decide scope.

## How a change is made

1. **Plan.** From the issue or the request, write `docs/plans/<branch>.md` with the
   `plan-from-issue` skill, then stop for approval. Code under `app/` and `tests/` cannot be
   edited before the plan exists, nor on `main` (`.claude/hooks/require_plan.py`).
2. **Implement stage by stage.** After each stage: lint (the `lint_after_write.py` hook reports
   ruff findings after every write) and the tests the stage touches. If the plan proves wrong,
   stop and update the plan first.
3. **Review before the PR** with the `pre-pr-review` skill or the `reviewer` agent; fix what
   it finds.
4. **Open the PR** with what changed, why, and what was checked. CI gates it; the engineer reviews
   and merges. A failure is diagnosed with the `triage-failure` skill, never re-run until green.

## Rules of this codebase

- Every test has exactly one of `smoke` / `regression` and an `@allure.title`; outside
  `tests/unit` it names a requirement from `tests/requirements.py`. Collection fails otherwise.
- Tests own their data: a fresh merchant per test through the factories, cleaned up after. Nothing
  is shared between tests, so `pytest -n auto` runs them in any order.
- UI: page objects in `tests/pages`, locators by test id, label or role; data comes from the API.
- Waits go through `eventually(...)` (`tests/utils/waiting.py`); no sleeps.
- No global retries; `@pytest.mark.flaky` needs a written reason.
- Tests that write data are `destructive` (added through the fixtures); on `TARGET_ENV=staging` or
  `production` they are skipped and writes are refused.
- No secrets in the repository: credentials are generated per run by `scripts/make_env.sh` into the
  git-ignored `.env`, which the agent does not read.
- Conventional Commits; one branch and one concern per change; never push to `main`, never
  force-push or rewrite history (`.claude/hooks/guard_commands.py` refuses those commands).

## Definition of done

- `ruff check .` and `ruff format --check .` pass; `pytest --collect-only -q` collects.
- The affected tests pass on the compose stack:
  `docker compose run --rm tests pytest -n auto <paths>`.
- README and `docs/test-strategy.md` counts match when tests were added or removed.
- The PR is green.

## Where things are

- How to run everything: [README](README.md); what is tested where and why:
  [docs/test-strategy.md](docs/test-strategy.md).
- Agent setup: `.claude/settings.json` (hooks), `.claude/hooks/`, `.claude/skills/`,
  `.claude/agents/`. Local overrides go in `.claude/settings.local.json` (git-ignored).
