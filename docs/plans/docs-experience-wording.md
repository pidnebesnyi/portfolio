# Plan: state the years of experience precisely

Branch: `docs/experience-wording` · Request: the engineer

## Goal

The landing page and the CV say how the six years in QA split: five of them writing automated tests,
nearly four as a dedicated automation engineer.

## Acceptance criteria

- `site/index.html` and `site/cv.pdf` use the same wording.
- Nothing else in the CV changes; it stays two pages long and carries no phone number.
- The built page does not scroll sideways at 320 and 375 px.

## Stages

1. **Wording**: Files: `site/index.html`, `site/cv.pdf`. Check: compare the text of the old and new PDF, build the page
   with `scripts/build_site.py` and open it at three widths.
