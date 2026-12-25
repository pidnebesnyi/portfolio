# Plan: tests for defects the suite did not catch, and a tighter command guard

Branch: `test/uncaught-defects` · Request: the engineer (bug hunt of 2026-12-24)

## Goal

The suite fails when an event is missing or published twice, when a merchant token can delete a
merchant, and when the login page tells an unknown email apart from a wrong password. The command
guard refuses the ordinary spellings that got through.

## Facts

- Mutating the app showed that `payment.voided` could be dropped, `payment.created` republished on
  an idempotent replay and `payment.refunded` sent twice with every test still passing.
- Only the pinned contract noticed a missing admin check on `DELETE /merchants/{id}`.
- The wrong password test never tried an unknown email.
- The guard matched the raw command line, so quotes, `-uf`, `git -C` and `main&&` got through.

## Assumptions and open questions

- "Published after the commit" is not observable from outside without new technique, so the claim
  is narrowed to what the tests check. The text of issue #43 is the engineer's to change.

## Acceptance criteria

- Each of the listed app mutations fails at least one test; the new tests pass repeatedly.
- The guard refuses everything it refused before, plus the listed spellings.

## Stages

1. **Events**: a marker event proves nothing extra was published. Files:
   `tests/events/test_payment_events.py`, `docs/test-strategy.md`, `tests/requirements.py`.
2. **Delete access**: `tests/api/test_merchants.py`.
3. **Unknown email**: `tests/ui/test_login.py`.
4. **Command guard**: `.claude/hooks/guard_commands.py`, `tests/unit/test_agent_hooks.py`.

## Out of scope

- False positives of the old rules and other spellings not listed: the engineer decides.

## Risks

- Event order: the queue keeps publish order and requests are sent one after another.

## Done when

`ruff check .`, `ruff format --check .`, `pytest --collect-only -q` and the affected tests pass.
