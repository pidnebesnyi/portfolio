# Plan: <one line: what changes and why>

Branch: `<type>/<short-name>` · Request: #<issue> (`<REQUIREMENT-ID>`) or "the engineer"

## Goal

<What is true when this is done, in one or two sentences.>

## Facts

- <From the issue: acceptance criteria, risk.>
- <From the code: the clients, factories, page objects and tests that already cover this area.>

## Assumptions and open questions

- <Anything not confirmed by the issue or the code. Each one is a question for the reviewer.>

## Acceptance criteria

- <Checkable statements. "A refund above the amount is refused with 422 and changes nothing.">

## Stages

1. **<Name>**: <what changes>. Files: `<path>`. Tests: `<path::test>`. Check: `<command>`.
2. **<Name>**: ...

## Out of scope

- <What is deliberately not done, and why.>

## Risks

- <Flakiness, shared state under xdist, data left behind, slow waits; and how each is avoided.>

## Done when

`ruff check .`, `ruff format --check .`, `pytest --collect-only -q` and the affected tests pass;
README and `docs/test-strategy.md` counts are updated if tests were added; the PR is green.
