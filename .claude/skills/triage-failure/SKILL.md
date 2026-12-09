---
name: triage-failure
description: Find out why a test failed or flaked, classify it (product bug, test bug, environment, flaky) and write a triage note, using the evidence the suite already attaches. Use for "why did this test fail", "triage the nightly", "is this flaky?".
---

# Triage a failure

The goal is a diagnosis, not a green run. A test is never re-run until it passes, and a retry is
never added to hide a failure.

## Steps

1. **Read the evidence first**, from the Allure report (nightly: `/report/`; PR: the
   `allure-results` artifact). Every failed test carries:
   - its steps (Arrange / Act / Assert) and the last HTTP request and response;
   - the last SQL and its result;
   - for a wait (`eventually`): every polling attempt and what it saw;
   - for a browser test: screenshot, trace and video, plus any unexpected 4xx/5xx response
     (page health) and soft style mismatches.
2. **Reproduce alone**:
   `docker compose run --rm tests pytest "<nodeid>" -vv` (serial: `-n` is never in addopts).
   Then in parallel with its neighbours (`-n auto` on its folder) if it passes alone.
3. **Classify**, with the evidence that decides it:

   | Class | Typical evidence | Next step |
   |-------|------------------|-----------|
   | Product bug | The response or the database contradicts the requirement | Issue with request, response and SQL from the report; the test stays red |
   | Test bug | Wrong expectation, shared data, a locator that matches two elements | Fix the test on a branch, with a plan |
   | Environment | Stack not healthy, port or broker down, CI runner limits | Fix the stack or the workflow; no test change |
   | Flaky | Passes and fails on the same code; timing in the polling attempts or trace | Find the race and remove it; `flaky(reason=...)` only as a dated, explained stopgap |

4. **Write the note** (in the PR, the issue or the chat):

   ```
   Test: <nodeid>
   Seen: <nightly / PR / local>, <date>, <how often>
   Class: <product bug | test bug | environment | flaky>
   Evidence: <the request/response, SQL row, polling attempt or trace frame that shows it>
   Cause: <one or two sentences>
   Next: <issue link, branch, or "none">
   ```

## Never

- Re-run until green and call it fixed.
- Add a global retry, a `sleep`, or a longer timeout without knowing what it waits for.
- Change an assertion to match what the product does now without checking the requirement.
