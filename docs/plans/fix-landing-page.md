# Plan: fix the landing page and coverage page bugs, publish the current CV

Branch: `fix/landing-page` · Request: the engineer (bug hunt of 2026-12-24)

## Goal

The published pages have an icon and a link preview, fit a 320 px screen, have a `<main>` and a way
back, and say only what the pipeline and the tests really do.

## Facts

- `scripts/build_site.py` copies `STATIC_FILES` next to the rendered `index.html`; the nightly
  workflow publishes the whole `site-build/` with `keep_files`, so new files need no workflow change.
- `tests/utils/api_coverage.py` renders `api-coverage.html`; the same file is also attached inside
  the Allure results, so its link to the landing page has to be absolute.

## Assumptions and open questions

- The favicon link in the coverage page is relative: right on the published site, simply absent
  inside Allure.

## Acceptance criteria

- `favicon.svg` and `og.png` (1200x630, under 150 KB) are in `site-build/`; both pages link the icon.
- `index.html` has canonical, Open Graph and Twitter card tags with absolute URLs.
- No horizontal overflow at 320, 375, 768 and 1280 px; the last run date stays on one line.
- The coverage page has `<main>` and a link to the landing page.
- On a phone, an API path wraps only after a slash, never inside a word.
- The wording of four claims matches the tests.

## Stages

1. **Icon and static files**: `site/favicon.svg`, `scripts/build_site.py`. Tests:
   `tests/unit/test_build_site.py`.
2. **Link preview**: `site/og.png`, meta tags. Tests: `tests/unit/test_build_site.py`.
3. **Coverage page**: main, link back, icon, no overflow. Tests: `tests/unit/test_api_coverage.py`.
4. **Landing wording and date**: `site/index.html`, `site/style.css`.
5. **CV**: copy the current PDF over `site/cv.pdf`.

## Out of scope

- The Allure and Locust pages, README, docs, workflows, `pyproject.toml`.
- Design, profile text, certificates.

## Risks

- Layout has no unit test: checked by hand in chromium and webkit, light and dark.

## Done when

`ruff check .`, `ruff format --check .` and `tests/unit` pass.
