# Plan: make the README, test strategy and config descriptions match the code

Branch: `docs/accuracy` · Request: the engineer (bug hunt of 2026-12-24)

## Goal

Every statement about requirements, CI, commands and markers is true for the code on this branch.

## Facts

- The requirement matrix can be derived from the collected `requirement` marks.
- CI durations are in the logs of the nightly and PR runs (`gh run view --log`).

## Assumptions and open questions

- Test counts are left as they are; they are updated once, after the other fix branches.

## Acceptance criteria

- The traceability table lists every module that names each requirement.
- The commands in the README work when followed as written.

## Stages

1. **Requirements**: matrix and the "every test" sentences. Files: `docs/test-strategy.md`, `README.md`. Check: compare with the collected marks.
2. **CI and markers**: durations, marker descriptions, the `markers` input example. Files: `README.md`, `pyproject.toml`, `.github/workflows/nightly.yml`. Check: `pytest --collect-only -q -m "smoke and not ui"`.
3. **Local runs**: load test and no-Docker instructions. Files: `README.md`. Check: follow them in a clean virtualenv.
4. **Other statements**: allowed HTTP errors, evidence, data creation. Files: `README.md`, `docs/test-strategy.md`.

## Out of scope

- Test counts, the landing page, the text of the requirement issues on GitHub.

## Risks

- Other open branches touch the same files; edits stay away from their lines.

## Done when

`ruff check .`, `ruff format --check .` and `pytest --collect-only -q` pass.
