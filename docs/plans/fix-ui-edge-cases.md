# Plan: fix the edge cases of the server-rendered pages

Branch: `fix/ui-edge-cases` · Request: the engineer (bug hunt of 2026-12-24)

## Goal

The pages never move money twice, never answer a person with a 500 or raw JSON, and stay usable on
a narrow screen.

## Facts

- The UI handlers (`app/routers/ui.py`) reuse the API route functions; templates are in
  `app/templates`; framework errors are shaped in `app/errors.py`, the pages' error page in
  `app/templating.py`.
- UI tests live in `tests/ui`; data comes from the API.

## Assumptions and open questions

- The double refund is closed without a schema change: the form carries the refunded amount it was
  rendered with, checked under the payment's row lock.
- The login form also tries the email in lower case: the other branch stores emails that way.
- The new-payment form is re-rendered with status 200 and the typed values after a validation error.

## Acceptance criteria

- Two posts of one rendered refund form make one refund; a double click ends on the success message.
- `created_to=9999-12-31` answers 200; crafted form posts never answer 500 or raw JSON.
- Every rendered page is `Cache-Control: no-store`.
- No horizontal overflow of the document at 320 and 1280 px.

## Stages

1. **Money**: refund guard and disabled button (`ui.py`, `payment_detail.html`).
2. **Server errors and input**: date bound, login, keys, whole numbers, kept form values, HTML
   error pages (`ui.py`, `errors.py`, `templating.py`, `templates`).
3. **Page**: cache header, "status has changed" hint next to the stale refund actions, layout, admin notice, table header.
4. Tests: `tests/ui/test_ui_http.py` (no browser) and the browser files in `tests/ui`.
   Check: `ruff check .`, `pytest -n auto tests/ui tests/bdd`, then the full suite.

## Out of scope

- The API routers, schemas, security and bootstrap (another branch). CSRF tokens.

## Risks

- The admin notice needs more than 50 merchants while other tests read the newest 50: the test
  inserts merchants dated in the past, so they push nobody off the list, and deletes them.

## Done when

`ruff check .`, `ruff format --check .`, `pytest --collect-only -q` and the affected tests pass.
