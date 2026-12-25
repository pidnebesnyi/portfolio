# Plan: a failed test publishes no credential, and read-only environments stay read-only

Branch: `fix/evidence-masking` · Request: the engineer (bug hunt of 2026-12-24)

## Goal

A failed test puts no password, JWT, TOTP secret or `.env` value into the Allure results, the
console or the Playwright trace. On a read-only `TARGET_ENV` neither SQL nor the browser can write.

## Facts

- `tests/clients/http.py` masks request and response attachments, and nothing else does: the
  failure text, step details, parameters and traces go out as they are.
- Everything Allure writes passes through the `report_*` hooks of its file logger.
- A Playwright trace is a zip of text files (actions, network, snapshots) and binary resources.
- `fetch_all` runs any SQL, and `page.request` does not pass through `context.route`.

## Assumptions and open questions

- A one-time code in a traceback is left as it is: six digits also occur in ids and it expires in
  30 seconds.

## Acceptance criteria

- Forced failures leave no `.env` value, generated password or JWT in results, console or traces.
- Traces of failed UI tests still open, with the credentials replaced by `***`.
- On a read-only environment the database refuses `INSERT ... RETURNING`, and the browser and
  `page.request` send no write except the two login forms.

## Stages

1. **Redaction**: one `redact()` for known secrets and JWTs, applied to the failure report, to
   what Allure writes and to traces; secrets are registered where they are already known (settings,
   the client's masking). Files: `tests/utils/redaction.py`, `tests/conftest.py`,
   `tests/config.py`, `tests/clients/`, `tests/utils/allure_evidence.py`. Tests:
   `tests/unit/test_secret_masking.py`.
2. **Read-only**: a read-only connection option and a browser guard. Files:
   `tests/utils/environment.py`, `tests/utils/db.py`, `tests/ui/conftest.py`. Tests:
   `tests/unit/test_environment.py`.

## Out of scope

- Videos and screenshots: pictures, in which the password fields show dots.

## Risks

- A short secret would mask ordinary text: values under 8 characters are not registered.
- pytest shortens long values in tracebacks: secret fields are left out of reprs, and the JWT
  pattern also matches a shortened token.

## Done when

`ruff check .`, `ruff format --check .`, `pytest --collect-only -q` and the affected tests pass;
the PR is green.
