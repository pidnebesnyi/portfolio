"""Fixture layers (outermost first):

  session   settings -> OpenAPI document -> http client -> admin token -> admin API, db
  function  merchant_factory -> merchant (fresh, unique per test) -> payment_factory

Failure evidence (last request/response/SQL, and for UI tests screenshot, trace, video) is
attached to the Allure result by the hooks below; see tests/utils/allure_evidence.py.

Anything a test mutates hangs off a function-scoped merchant, so pytest-xdist workers never
share data and every test can run alone, in any order.
"""

import contextlib
from collections.abc import Generator, Iterator
from pathlib import Path
from typing import Any

import allure
import httpx
import pytest
from playwright.sync_api import Error as PlaywrightError
from pydantic import ValidationError

from tests.clients.auth_api import AuthApi
from tests.clients.http import LoggedHttpClient
from tests.clients.merchants_api import MerchantsApi
from tests.clients.payments_api import PaymentsApi
from tests.config import Settings, TargetSettings
from tests.factories.merchant_factory import MerchantAccount, MerchantFactory
from tests.factories.payment_factory import PaymentFactory
from tests.requirements import REQUIREMENTS
from tests.ui import design_tokens
from tests.utils import api_coverage, evidence, redaction
from tests.utils.aaa import set_test_body_running, start_test
from tests.utils.allure_evidence import (
    append_run_metadata,
    attach_failure_evidence,
    clear_browser_artifacts,
    write_run_metadata,
)
from tests.utils.allure_links import annotate, label_suites
from tests.utils.app_log import AppLog
from tests.utils.db import Database
from tests.utils.environment import is_destructive, is_read_only, skip_reason
from tests.utils.font_integrity import FontRecorder, font_problems, format_font_report
from tests.utils.openapi import OpenApiContract
from tests.utils.page_health import (
    ALLOW_HTTP_ERRORS,
    PageHealthMonitor,
    allowance_from_marker,
    format_report,
)
from tests.utils.tokens import totp_code

API_COVERAGE = pytest.StashKey[list[dict[str, Any]]]()
TIER_MARKERS = {"smoke", "regression"}
FAILED = pytest.StashKey[bool]()
TARGET_ENV = pytest.StashKey[str]()
FONTS = pytest.StashKey[FontRecorder]()

# On import: allure-pytest creates its file logger later, in pytest_configure.
redaction.mask_allure_writes()


def pytest_configure(config: pytest.Config) -> None:
    """Fail the whole run, before anything is collected or sent, on an unknown TARGET_ENV."""
    try:
        config.stash[TARGET_ENV] = TargetSettings().target_env
    except ValidationError as error:
        raise pytest.UsageError(f"invalid TARGET_ENV: {error.errors()[0]['msg']}") from None


# tryfirst: the `destructive` marker added below must exist before pytest applies -m expressions.
@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Every test belongs to exactly one tier, so -m expressions in CI select what we think,
    has an Allure title, stays a separate test in the report, and (outside tests/unit) traces to a
    known requirement.
    Tests that change data are marked `destructive`, and skipped on a read-only TARGET_ENV."""
    target_env = config.stash[TARGET_ENV]
    report_keys: set[tuple[str, ...]] = set()
    for item in items:
        names = (m.name for m in item.iter_markers())
        if is_destructive(getattr(item, "fixturenames", ()), names, item.nodeid):
            item.add_marker(pytest.mark.destructive)
            if is_read_only(target_env):
                item.add_marker(pytest.mark.skip(reason=skip_reason(target_env)))
        tiers = TIER_MARKERS & {m.name for m in item.iter_markers()}
        if len(tiers) != 1:
            raise pytest.UsageError(
                f"{item.nodeid} must carry exactly one of {sorted(TIER_MARKERS)}, "
                f"found {sorted(tiers)}"
            )
        # The report reads like prose, not function names (allure-pytest's own lookup of the title).
        if not getattr(getattr(item, "obj", None), "__allure_display_name__", None):
            raise pytest.UsageError(f"{item.nodeid} needs an Allure title: add @allure.title(...)")
        # Allure tells a test's cases apart by their values: a string as it is, the rest by repr.
        # Cases that look alike there (1050 and "1050") are merged into one test in the report.
        if callspec := getattr(item, "callspec", None):
            values = (
                v if isinstance(v, str) else repr(v) for _, v in sorted(callspec.params.items())
            )
            key = (item.nodeid.partition("[")[0], *values)
            if key in report_keys:
                raise pytest.UsageError(
                    f"{item.nodeid}: the Allure report would merge it with another case of this "
                    "test, make their parameter values differ as text"
                )
            report_keys.add(key)
        # The requirement trace (tests/requirements.py); unit tests check tooling, not the product.
        req_ids = {str(m.args[0]) for m in item.iter_markers("requirement")}
        if unknown := sorted(req_ids - REQUIREMENTS.keys()):
            raise pytest.UsageError(
                f"{item.nodeid}: unknown requirement {unknown}, add it to tests/requirements.py"
            )
        if not req_ids and not item.nodeid.startswith("tests/unit/"):
            raise pytest.UsageError(f"{item.nodeid} needs a requirement: add requirement(...)")
        # Retries are opt-in per test and must say why (pytest-rerunfailures reads `reruns`).
        for flaky in item.iter_markers("flaky"):
            if not flaky.kwargs.get("reason"):
                raise pytest.UsageError(f"{item.nodeid}: @pytest.mark.flaky needs reason=...")
        # Allowed browser HTTP errors are declared with a reason (tests/utils/page_health.py).
        for allow in item.iter_markers(ALLOW_HTTP_ERRORS):
            try:
                allowance_from_marker(*allow.args, **allow.kwargs)
            except ValueError as exc:
                raise pytest.UsageError(f"{item.nodeid}: {exc}") from exc


def pytest_sessionstart(session: pytest.Session) -> None:
    """Once per run, in the xdist controller only: Allure run metadata, clean browser artifacts."""
    config = session.config
    if hasattr(config, "workerinput"):
        return
    if alluredir := config.getoption("allure_report_dir"):
        write_run_metadata(str(alluredir), Settings())
    clear_browser_artifacts(str(config.getoption("output")))


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item: pytest.Item) -> None:
    """Arrange / Act / Assert labels (tests/utils/aaa.py) for every test except the Gherkin
    scenarios, which already say Given / When / Then."""
    start_test(labels_on=not item.nodeid.startswith("tests/bdd/"))


def pytest_sessionfinish(session: pytest.Session) -> None:
    """API coverage (tests/utils/api_coverage.py). A worker hands its tally to the controller
    through workeroutput; the controller (or the only process, without xdist) writes the files."""
    config = session.config
    if hasattr(config, "workerinput"):
        config.workeroutput["api_coverage"] = api_coverage.snapshot()
        return
    merged = api_coverage.merge([api_coverage.snapshot(), *config.stash.get(API_COVERAGE, [])])
    alluredir = config.getoption("allure_report_dir")
    if alluredir and merged["declared"]:  # no declared operations: no API test loaded the spec
        matrix = api_coverage.build_matrix(merged)
        api_coverage.write(str(alluredir), matrix)
        append_run_metadata(str(alluredir), api_coverage.summary_properties(matrix))


@pytest.hookimpl(optionalhook=True)
def pytest_testnodedown(node: Any, error: object) -> None:
    """xdist controller: collect what each worker recorded, before the session finishes."""
    output = getattr(node, "workeroutput", None) or {}
    if "api_coverage" in output:
        node.config.stash.setdefault(API_COVERAGE, []).append(output["api_coverage"])


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item: pytest.Item) -> Generator[None, object, None]:
    """Mark the test body, so requests made in it are labelled `Act:`."""
    set_test_body_running(True)
    try:
        yield
    finally:
        set_test_body_running(False)


def _redact_report(report: pytest.TestReport) -> None:
    """The traceback and captured output pytest prints, without credentials. A clean report is
    left as pytest built it; a redacted traceback becomes plain text."""
    text = report.longreprtext
    if (clean := redaction.redact(text)) != text:
        report.longrepr = clean
    report.sections = [(name, redaction.redact(content)) for name, content in report.sections]


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item) -> Generator[None, object, None]:
    """Attach evidence to failed tests. Browser files only exist once the fixtures that record
    them have been torn down, so the attaching happens in the teardown report."""
    report = (yield).get_result()
    _redact_report(report)
    if report.when in ("setup", "call") and report.failed:
        item.stash[FAILED] = True
    elif report.when == "teardown" and (item.stash.get(FAILED, False) or report.failed):
        # A failure in teardown (the page health check, a cleanup) deserves the same evidence.
        attach_failure_evidence(item)


# --- session layer -----------------------------------------------------------------------


@pytest.fixture(scope="session")
def settings() -> Settings:
    return Settings()


@pytest.fixture(scope="session")
def openapi_spec(settings: Settings) -> dict[str, Any]:
    """The OpenAPI document the running service publishes about itself."""
    with httpx.Client(base_url=settings.base_url, trust_env=False) as client:
        response = client.get("/openapi.json", timeout=settings.http_timeout_s)
    response.raise_for_status()
    spec: dict[str, Any] = response.json()
    api_coverage.note_spec(spec)
    return spec


@pytest.fixture(scope="session")
def http(settings: Settings, openapi_spec: dict[str, Any]) -> Iterator[LoggedHttpClient]:
    """Every response through this client is checked against the service's OpenAPI document."""
    client = LoggedHttpClient(
        settings.base_url,
        settings.http_timeout_s,
        settings.target_env,
        contract=OpenApiContract(openapi_spec),
    )
    yield client
    client.close()


@pytest.fixture(scope="session")
def auth_api(http: LoggedHttpClient) -> AuthApi:
    return AuthApi(http)


@pytest.fixture(scope="session")
def admin_token(settings: Settings, auth_api: AuthApi) -> str:
    """Admin login is two steps (password, then TOTP); do it once per xdist worker."""
    step_one = auth_api.login(settings.admin_email, settings.admin_password).expect(200)
    assert step_one.mfa_required is True
    assert step_one.mfa_token
    step_two = auth_api.two_factor(step_one.mfa_token, totp_code(settings.admin_totp_secret))
    return step_two.expect(200).access_token


@pytest.fixture(scope="session")
def admin_api(http: LoggedHttpClient, admin_token: str) -> MerchantsApi:
    return MerchantsApi(http, admin_token)


@pytest.fixture(scope="session")
def db(settings: Settings) -> Database:
    return Database(settings.db_dsn, settings.target_env)


@pytest.fixture(scope="session")
def app_log(settings: Settings) -> AppLog:
    """The app's JSON request log; tests that need it skip when APP_LOG_FILE is not set."""
    if not settings.app_log_file:
        pytest.skip("APP_LOG_FILE is not set: point it at the file the app writes (LOG_FILE)")
    return AppLog(Path(settings.app_log_file))


@pytest.fixture(autouse=True)
def _allure_metadata(request: pytest.FixtureRequest, settings: Settings) -> None:
    evidence.reset()
    annotate(request.node, settings.repo_url)
    label_suites(request.node.nodeid)


@pytest.fixture(autouse=True)
def page_health(request: pytest.FixtureRequest) -> Iterator[PageHealthMonitor | None]:
    """Fails a browser test whose page got an HTTP error (>= 400) the test did not allow with
    `@pytest.mark.allow_http_errors(...)`, or downloaded a font file other than the expected one
    (tests/utils/font_integrity.py). Reaches every test that uses `page`, directly or through
    merchant_page / admin_page, in tests/ui and in Gherkin scenarios alike; None otherwise.

    The failure is raised in teardown with the findings attached to the Allure result. A test
    that already failed keeps its own error: the findings are attached, nothing more is raised."""
    if "page" not in request.fixturenames:
        yield None
        return
    page = request.getfixturevalue("page")
    allowances = [
        allowance_from_marker(*m.args, **m.kwargs)
        for m in request.node.iter_markers(ALLOW_HTTP_ERRORS)
    ]
    monitor = PageHealthMonitor(allowances)
    fonts = FontRecorder()
    monitor.hooks.append(fonts.record)
    request.node.stash[FONTS] = fonts
    monitor.attach(page)
    yield monitor
    with contextlib.suppress(PlaywrightError):  # page closed or crashed: judge what was seen
        page.evaluate("0")  # a round trip: events that already arrived are delivered before it
    reports = []
    if unexpected := monitor.unexpected():
        report = format_report(unexpected)
        allure.attach(
            report, name="unexpected HTTP errors", attachment_type=allure.attachment_type.TEXT
        )
        reports.append(report)
    if problems := font_problems(fonts.fonts, design_tokens.EXPECTED_FONTS, fonts.unreadable):
        report = format_font_report(problems)
        allure.attach(report, name="font integrity", attachment_type=allure.attachment_type.TEXT)
        reports.append(report)
    if reports and not request.node.stash.get(FAILED, False):
        pytest.fail("\n\n".join(reports), pytrace=False)


@pytest.fixture
def page_fonts(
    page_health: PageHealthMonitor | None, request: pytest.FixtureRequest
) -> FontRecorder:
    """The font responses the page of this test has received so far."""
    return request.node.stash[FONTS]


# --- function layer ----------------------------------------------------------------------


@pytest.fixture
def merchant_factory(http: LoggedHttpClient, admin_api: MerchantsApi) -> Iterator[MerchantFactory]:
    factory = MerchantFactory(http, admin_api)
    yield factory
    factory.cleanup()


@pytest.fixture
def merchant(merchant_factory: MerchantFactory) -> MerchantAccount:
    return merchant_factory.create("merchant-a")


@pytest.fixture
def other_merchant(merchant_factory: MerchantFactory) -> MerchantAccount:
    return merchant_factory.create("merchant-b")


@pytest.fixture
def api(merchant: MerchantAccount) -> PaymentsApi:
    """Payments API authenticated as this test's own merchant."""
    return merchant.api


@pytest.fixture
def payment_factory(api: PaymentsApi, db: Database) -> Iterator[PaymentFactory]:
    factory = PaymentFactory(api, db)
    yield factory
    factory.cleanup()
