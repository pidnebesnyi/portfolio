# Plan: the API refuses bad input cleanly and documents only the errors it can return

Branch: `fix/api-edge-cases` · Request: the engineer (bug hunt of 2026-12-24)

## Goal

No input found in the bug hunt gives a 500, two different passwords cannot open one account, and
the OpenAPI document declares only statuses a route can return.

## Facts

- The 422 body echoes `input`; a lone surrogate or NaN cannot be serialised (500), and a rejected
  password is sent back to the caller.
- `create_payment` calls `session.flush()` outside the `try`: a merchant deleted mid-request is a
  foreign key violation (500).
- bcrypt reads 72 bytes; the schema limits characters.
- Emails are compared case-sensitively.
- `ERROR_RESPONSES` is attached to whole routers.

## Assumptions and open questions

- Emails are stored and looked up in lower case. No data migration: the database of this lab is
  created empty. The UI login form is lower-cased in the branch that changes the UI.
- The password byte limit at login lives in `app/security.py`, so the UI login gets it too. An
  admin password over 72 bytes now fails at boot instead of being cut silently.

## Acceptance criteria

- Unserialisable input is a 422; no 422 body contains the rejected value.
- A payment whose merchant is deleted mid-request is 401 `invalid_token`.
- A password over 72 bytes is a 422 on create and a 401 on login.
- The same email in another case is the same account.
- An email longer than 255 characters once lower-cased is a 422.
- A blank merchant name or card token is a 422.
- A key over 255 characters is 400 `idempotency_key_too_long`.
- Each operation declares only the error statuses it can return.

## Stages

1. **422 body**: `app/errors.py`, `tests/api/test_unserialisable_input.py`.
2. **Delete race**: `app/security.py`, `app/routers/payments.py`, `tests/utils/db.py`,
   `tests/db/test_delete_during_payment.py`.
3. **Passwords, emails, blank values, long key**: `app/security.py`, `app/schemas.py`,
   `app/bootstrap.py`, `app/errors.py`, `tests/api/`.
4. **Declared statuses**: `app/errors.py`, routers, `tests/contract/`.

Each stage: the test fails first, then `pytest -n auto` on the folders touched.

## Out of scope

- UI router and templates (changed in another branch).

## Risks

- The race test holds a row lock: it commits as soon as the request is seen waiting on that lock
  (no sleep), and the transaction is closed on any failure.

## Done when

`ruff check .`, `ruff format --check .`, `pytest --collect-only -q` and the affected tests pass;
the pinned OpenAPI document is regenerated; the PR is green.
