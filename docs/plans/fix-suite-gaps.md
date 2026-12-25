# Plan: the Allure report shows every test once and no generated password

Branch: `fix/suite-gaps` · Request: the engineer (bug hunt of 2026-12-24)

## Goal

No two tests share an Allure historyId, so the report does not merge them, and a generated
password never appears as a test parameter.

## Facts

- allure-pytest builds the historyId from the full name and the raw parameter values: a string is
  hashed as it is, anything else by `repr`. So `1050` and `"1050"` give the same id.
- `norm_amount` accepts numeric text, so `"1050.00"` still checks the text case.
- `tests/api/test_merchants.py` passes a generated password through `parametrize`, and
  allure-pytest publishes every parameter value.

## Assumptions and open questions

- A collection check in `tests/conftest.py` is the natural guard: the other report rules (title,
  tier, requirement) already fail collection there.

## Acceptance criteria

- A full run has as many distinct historyIds as results.
- Collection fails when two cases of one test would share a historyId.
- No generated password, JWT, TOTP secret or `.env` value in a parameter, title, step or
  attachment of a full run.

## Stages

1. **Guard and duplicate**: check at collection, seen failing on the current parameters; then
   `"1050"` becomes `"1050.00"`. Files: `tests/conftest.py`,
   `tests/unit/test_payment_compare.py`. Check: `pytest --collect-only -q`.
2. **Password parameter**: parametrize by password length and generate the password in the test.
   Files: `tests/api/test_merchants.py`. Check: `pytest -n auto tests/api`.

## Out of scope

- Hardcoded invalid inputs such as `"secret-password"`: they are not credentials.

## Risks

- The guard compares what allure-pytest hashes; an allure upgrade could change that rule.

## Done when

`ruff check .`, `ruff format --check .`, `pytest --collect-only -q` and the affected tests pass;
the PR is green.
