---
name: pre-pr-review
description: Review the current branch against main with this repository's checklist before a pull request is opened. Read-only; reports findings, changes nothing. Use for "review my branch", "ready for PR?", "pre-PR review".
---

# Pre-PR review

Runs before every pull request. It checks only what the branch adds or changes, never
rewrites code, and reports findings for the engineer (or the implementing agent) to fix.

## Steps

1. **Collect the change**: `git diff --name-only main...HEAD` and `git diff main...HEAD`.
   Review new and edited lines; read the surrounding file only for context.
2. **Run the gates** and record their output:
   - `ruff check .` and `ruff format --check .`
   - `docker compose run --rm tests pytest --collect-only -q` (collection enforces markers,
     Allure titles and requirement ids, see `tests/conftest.py`)
   - the affected tests, e.g. `docker compose run --rm tests pytest -n auto tests/api/test_refunds.py`
3. **Delegate the reading** to the `reviewer` agent (`.claude/agents/reviewer.md`) with the diff
   and the checklist below, or go through the checklist yourself.
4. **Report**: one table, most severe first: file:line, what is wrong, why it matters, the
   suggested fix. Then the gate results. Say "nothing found" when nothing is found.

## Checklist

**Plan**
- The branch has its plan in `docs/plans/`, and the diff does what the plan says, no more.

**Tests**
- Exactly one of `smoke` / `regression`; an `@allure.title`; outside `tests/unit` a
  `requirement("<ID>")` that exists in `tests/requirements.py`.
- Data only through factories and API fixtures (`tests/factories`, `merchant`, `payment_factory`);
  every test owns its data, so it is safe under `pytest -n auto` in any order.
- SQL checks filter by the test's own merchant.
- No sleeps: waits go through `eventually(...)` in `tests/utils/waiting.py`.
- No new retry: `@pytest.mark.flaky` only with `reason=`, and the reason is a real one.
- A test that expects an HTTP error in the browser says so with `allow_http_errors(..., reason=...)`.
- Assertions check behaviour the requirement names, not implementation details.

**UI**
- Actions and locators live in page objects (`tests/pages`); locators by test id, label or role,
  not CSS paths or text that changes.
- UI tests take their data from the API and verify only what the UI shows.

**Code**
- Typed; API responses parsed into the Pydantic models in `tests/models`.
- No secrets, tokens or one-time codes in code, logs, Allure steps or fixtures.
- New helpers in `tests/utils` have unit tests in `tests/unit`.

**Docs**
- Test counts in README and `docs/test-strategy.md` match when tests were added or removed.
- A new kind of check is described in README "Framework decisions".
