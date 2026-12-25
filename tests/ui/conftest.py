"""Browser fixtures. Playwright itself is configured by pytest-playwright (addopts in
pyproject.toml: trace/video kept on failure, screenshot on failure).

The UI is only verified here, never used to build data: payments and merchants come from the API
fixtures in tests/conftest.py. The exception is the login suite, which exercises the login form.
"""

from collections.abc import Iterator
from typing import Any
from urllib.parse import urlparse

import pytest
from playwright.sync_api import BrowserContext, Page, expect

from tests.clients.ui import UiClient
from tests.config import Settings
from tests.factories.merchant_factory import MerchantAccount
from tests.utils import ui_steps
from tests.utils.environment import guard_browser
from tests.utils.soft_checks import StyleCollector

SESSION_COOKIE = "session"


@pytest.fixture(scope="session", autouse=True)
def _expect_timeout() -> None:
    # One global value instead of per-call timeouts: a loaded CI runner running chromium next to
    # the app and the database is slower than a laptop, and expect() returns as soon as it holds.
    expect.set_options(timeout=10_000)


@pytest.fixture(scope="session", autouse=True)
def _allure_ui_steps() -> None:
    """Every expect(...) check of a browser test becomes a step in the Allure result."""
    ui_steps.install()


@pytest.fixture(scope="session", autouse=True)
def delete_output_dir() -> None:
    """Replaces the plugin fixture of the same name, which wipes the output directory in every
    xdist worker. The controller clears it once (pytest_sessionstart in tests/conftest.py)."""


@pytest.fixture(scope="session")
def base_url(settings: Settings) -> str:
    return settings.base_url


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args: dict[str, Any]) -> dict[str, Any]:
    # Fixed locale, timezone and viewport: dates and layout never depend on the machine.
    return {
        **browser_context_args,
        "locale": "en-US",
        "timezone_id": "UTC",
        "viewport": {"width": 1280, "height": 800},
    }


@pytest.fixture
def context(context: BrowserContext, settings: Settings) -> Iterator[BrowserContext]:
    """On a read-only TARGET_ENV the browser cannot write either; a test that tried fails."""
    refused = guard_browser(context, settings.target_env)
    yield context
    if refused:
        pytest.fail("\n".join(refused), pytrace=False)


def start_session(context: BrowserContext, settings: Settings, token: str) -> None:
    """Put an API token in the cookie the UI reads, as the login form would."""
    context.add_cookies(
        [
            {
                "name": SESSION_COOKIE,
                "value": token,
                "domain": urlparse(settings.base_url).hostname or "localhost",
                "path": "/ui",
                "httpOnly": True,
                "sameSite": "Lax",
            }
        ]
    )


@pytest.fixture
def merchant_page(
    page: Page, context: BrowserContext, merchant: MerchantAccount, settings: Settings
) -> Page:
    """A page already logged in as this test's merchant.

    The session is the merchant's API token placed in the cookie the UI reads, so tests that are
    not about logging in skip the form (and its cost) but still run against the real session.
    """
    start_session(context, settings, merchant.token)
    return page


@pytest.fixture
def admin_page(page: Page, context: BrowserContext, admin_token: str, settings: Settings) -> Page:
    """A page already logged in as the admin (the session an admin gets after the second factor)."""
    start_session(context, settings, admin_token)
    return page


@pytest.fixture
def anonymous_ui(settings: Settings) -> Iterator[UiClient]:
    """The pages over HTTP, without a session."""
    client = UiClient(settings.base_url, settings.http_timeout_s, settings.target_env)
    yield client
    client.close()


@pytest.fixture
def merchant_ui(merchant: MerchantAccount, settings: Settings) -> Iterator[UiClient]:
    """The pages over HTTP as this test's merchant, for what needs no browser."""
    client = UiClient(
        settings.base_url, settings.http_timeout_s, settings.target_env, merchant.token
    )
    yield client
    client.close()


@pytest.fixture
def admin_ui(admin_token: str, settings: Settings) -> Iterator[UiClient]:
    client = UiClient(settings.base_url, settings.http_timeout_s, settings.target_env, admin_token)
    yield client
    client.close()


@pytest.fixture
def soft_styles() -> Iterator[StyleCollector]:
    """Style checks that collect every mismatch; the test ends with `soft_styles.verify()`.
    Recorded mismatches that were never raised fail the test at teardown."""
    collector = StyleCollector(wait_visible=lambda locator: expect(locator).to_be_visible())
    yield collector
    collector.assert_none_pending()
