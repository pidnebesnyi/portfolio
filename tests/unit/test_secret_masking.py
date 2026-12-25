"""Credentials never leave with a failed test: known secrets and tokens are replaced in the
failure report, in what Allure writes and in Playwright traces (tests/utils/redaction.py)."""

import json
import zipfile
from pathlib import Path

import allure
import httpx
import pytest
from allure_commons import model2
from allure_commons.logger import AllureFileLogger

from tests.clients.http import mask_json
from tests.clients.responses import ApiResponse
from tests.config import Settings
from tests.factories.merchant_factory import MerchantAccount
from tests.utils import redaction

pytestmark = pytest.mark.regression

# Shaped like the real ones, made up for this file.
JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1bml0LXRlc3QifQ.c2lnbmF0dXJlLXBhcnQ"
SECRET = "unit-test-value-123456"


@allure.title("A registered secret and any JWT are replaced, the rest of the text stays")
def test_redact_replaces_secrets_and_tokens() -> None:
    redaction.register(SECRET)

    text = redaction.redact(f"login with {SECRET} returned {JWT} for user 7")

    assert text == "login with *** returned *** for user 7"


@allure.title("A token that pytest shortened in a traceback is replaced as well: cut {param_id}")
@pytest.mark.parametrize(
    "shortened",
    ["eyJhbGciOiJIUzI1NiJ9.eyJzd...XR1cmUtcGFydA", "eyJhbG...XR1cmUtcGFydA"],
    ids=["in-the-payload", "in-the-header"],
)
def test_redact_replaces_a_shortened_token(shortened: str) -> None:
    redaction.register(JWT)  # as in a run: the client has registered real tokens with that start

    assert redaction.redact(f"admin_token = '{shortened}'") == "admin_token = '***'"


@allure.title("The two ends of a secret pytest shortened in an assertion are replaced")
def test_redact_replaces_the_ends_of_a_shortened_secret() -> None:
    redaction.register(SECRET)
    shortened = f"assert '{SECRET[:9]}...{SECRET[-8:]}' == 'x'"

    assert redaction.redact(shortened) == "assert '***...***' == 'x'"


@allure.title("A short value is not registered, so ordinary text is not masked")
def test_short_values_are_not_registered() -> None:
    redaction.register("short")

    assert redaction.redact("a short list") == "a short list"


@allure.title("A value the HTTP client masks is remembered and masked everywhere else")
def test_masking_a_request_body_registers_the_value() -> None:
    mask_json({"email": "a@lab.test", "password": "masked-by-the-client"})

    assert redaction.redact("fill('masked-by-the-client')") == "fill('***')"


@allure.title("The settings keep their credentials out of their repr and register them")
def test_settings_hide_and_register_credentials() -> None:
    settings = Settings(
        _env_file=None,
        db_dsn="postgresql://postgres:database-pw-1234@db:5432/payments",
        rabbitmq_url="amqp://lab:broker-pw-1234@rabbitmq:5672/",
        admin_password="admin-pw-12345678",
        admin_totp_secret="JBSWY3DPEHPK3PXP",
        jwt_secret="jwt-secret-12345678",
    )
    values = [
        "database-pw-1234",
        "broker-pw-1234",
        "admin-pw-12345678",
        "JBSWY3DPEHPK3PXP",
        "jwt-secret-12345678",
    ]

    assert [value for value in values if value in repr(settings)] == []
    assert [value for value in values if value in redaction.redact(" ".join(values))] == []


@allure.title("A merchant account keeps its password and token out of its repr")
def test_merchant_account_repr_has_no_credentials() -> None:
    account = MerchantAccount(
        id=None, name="n", email="e@lab.test", password="pw-in-account", token=JWT, api=None
    )

    assert "pw-in-account" not in repr(account)
    assert "eyJ" not in repr(account)


@allure.title("A failed status check quotes the response body with its token masked")
def test_status_check_message_masks_the_body() -> None:
    raw = httpx.Response(200, json={"access_token": "opaque-token-value", "token_type": "bearer"})

    with pytest.raises(AssertionError) as failure:
        ApiResponse(raw).expect_error(401, "invalid_credentials")

    assert "opaque-token-value" not in str(failure.value)
    assert "bearer" in str(failure.value)


@allure.title("Failure text, parameters and attachments are masked when Allure writes them")
def test_allure_files_are_written_masked(tmp_path: Path) -> None:
    redaction.register(SECRET)
    redaction.mask_allure_writes()
    logger = AllureFileLogger(str(tmp_path))
    details = model2.StatusDetails(trace=f"token={JWT}")
    result = model2.TestResult(uuid="1", name="t", statusDetails=details)

    logger.report_result(result)
    logger.report_attached_data(f"sent {SECRET}", "a-attachment.txt")
    logger.report_attached_data(b"\x89PNG\xff", "b-attachment.png")

    (written,) = tmp_path.glob("*-result.json")
    assert json.loads(written.read_text())["statusDetails"]["trace"] == "token=***"
    assert (tmp_path / "a-attachment.txt").read_text() == "sent ***"
    assert (tmp_path / "b-attachment.png").read_bytes() == b"\x89PNG\xff"


@allure.title("A Playwright trace keeps its entries, with the credentials replaced")
def test_trace_is_masked_in_place(tmp_path: Path) -> None:
    trace = tmp_path / "trace.zip"
    with zipfile.ZipFile(trace, "w") as archive:
        archive.writestr("trace.network", f'{{"cookie": "session={JWT}", "url": "/ui/payments"}}')
        archive.writestr("resources/font.woff2", b"\xff\xfe\x00")

    redaction.redact_zip(trace)

    with zipfile.ZipFile(trace) as archive:
        assert archive.read("trace.network") == b'{"cookie": "session=***", "url": "/ui/payments"}'
        assert archive.read("resources/font.woff2") == b"\xff\xfe\x00"
