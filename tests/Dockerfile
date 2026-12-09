# Build context is the repository root. The Playwright base image carries the browsers; its tag
# must equal the playwright version pinned in requirements-test.txt (1.49.1).
FROM mcr.microsoft.com/playwright/python:v1.49.1-noble
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /work
COPY requirements-test.txt .
RUN pip install --no-cache-dir -r requirements-test.txt
COPY pyproject.toml ./
COPY tests ./tests
# The unit tests import scripts/build_site.py and check the landing template against it.
COPY scripts ./scripts
COPY site ./site
# tests/unit/test_agent_hooks.py loads the agent's hooks from their files.
COPY .claude/hooks ./.claude/hooks
CMD ["pytest", "-n", "auto"]
