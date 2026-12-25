# Plan: keep only the latest Allure report on gh-pages

Branch: `ci/report-size` · Request: the engineer (bug hunt of 2026-12-24)

## Goal

`/report/` on gh-pages holds one report plus the trend history, so the site stays far below the
GitHub Pages limit of 1 GB, and no History tab link leads to a removed page.

## Facts

- Every nightly publishes with `keep_files: true`, so old `report/data/` files are never removed:
  about 700 MB after 87 runs, about 10 MB more each night.
- With `keep_files: false` and `destination_dir: report`, peaceiris/actions-gh-pages@v4 clears only
  `report/`. `/load/` and the root files stay.
- Allure 2.32.0 writes a `reportUrl` per earlier run into `history/`, taken from `executor.json`.
  The History tab links to it; without it the same row is plain text (status and time).
- peaceiris clears the folder with `git rm`, which takes more than 20 minutes of CPU on the
  327,000 files of 2026-12-24 (measured on a laptop). The `report` job has a 15 minute timeout, so
  gh-pages is cleaned once by hand before the merge. After that a publish removes only one report's
  files (about 4,400, a few seconds).
- Node 20 is past its end of life; it only installs the Allure CLI.

## Assumptions and open questions

- None. Losing the links to old runs is the price of removing the old runs.

## Acceptance criteria

- After a publish, `report/` holds only the new report; `/load/` and the root files are unchanged.
- Trend graphs and the History tab still show earlier runs, with no link to a missing page.

## Stages

0. **One-off cleanup, before the merge**: one normal commit on gh-pages (no force push) that
   leaves the latest nightly report in `report/`, without `reportUrl`, and does not touch the root
   or `/load/`.
1. **Publish**: `keep_files: false` on the `/report/` step, comments corrected.
   Files: `.github/workflows/nightly.yml`.
2. **History links**: no `reportUrl` in `executor.json`, strip it from the restored history.
3. **Node**: version 24 for the Allure CLI step.

## Out of scope

- Rewriting gh-pages history (the branch's git objects stay; only the published files shrink).
- Keeping several old reports side by side.

## Risks

- Merged without the cleanup, every nightly would time out in the publish step. Merge only after
  the cleanup commit is on gh-pages.
- A nightly or load run between preparing and pushing the cleanup makes the push a rejected
  non-fast-forward: prepare the commit again on the new tip.
- A workflow change is not covered by PR checks: it is simulated locally (restore, generate,
  publish into a copy of gh-pages), and the first nightly after the merge is checked by hand.

## Done when

The simulation shows the criteria above and the first nightly after the merge publishes green.
