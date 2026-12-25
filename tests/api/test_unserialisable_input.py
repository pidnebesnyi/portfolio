"""Values that are legal on the wire but cannot be written back as JSON, and what a 422 repeats."""

import allure
import pytest

from tests.clients.http import LoggedHttpClient
from tests.clients.merchants_api import MerchantsApi
from tests.clients.responses import parse
from tests.factories.merchant_factory import MerchantAccount
from tests.utils.allure_links import area, requirement

pytestmark = area("Input validation")

JSON_HEADERS = {"Content-Type": "application/json"}
PAYMENT = '{"amount": %s, "currency": "UAH", "card_token": "tok_success", "description": "%s"}'


def _expect_validation_error(
    http: LoggedHttpClient, path: str, body: str, token: str | None = None
) -> None:
    raw = http.request(
        "POST",
        path,
        token=token,
        content=body.encode(),
        headers={**JSON_HEADERS, "Idempotency-Key": "unserialisable"},
    )

    parse(raw, None).expect_error(422, "validation_error")


@pytest.mark.regression
@requirement("AUTH-LOGIN")
@pytest.mark.parametrize(
    ("path", "body"),
    [
        pytest.param("/auth/login", r'{"email": "a@lab.test", "password": "\ud800"}', id="login"),
        pytest.param("/auth/2fa", r'{"mfa_token": "a", "code": "\ud800"}', id="2fa"),
        pytest.param("/auth/login", '{"email": NaN, "password": "p"}', id="login-nan"),
    ],
)
@allure.title("A value that cannot be echoed is a validation error: {param_id}")
def test_unserialisable_login_input_is_a_validation_error(
    http: LoggedHttpClient, path: str, body: str
) -> None:
    _expect_validation_error(http, path, body)


@pytest.mark.regression
@requirement("PAY-CREATE")
@pytest.mark.parametrize(
    "body",
    [
        pytest.param(PAYMENT % ("100", r"\ud800"), id="lone-surrogate"),
        pytest.param(PAYMENT % ("NaN", "d"), id="nan"),
        pytest.param(PAYMENT % ("Infinity", "d"), id="infinity"),
        pytest.param(PAYMENT % ("1e400", "d"), id="1e400"),
    ],
)
@allure.title("A payment with a value that cannot be echoed is a validation error: {param_id}")
def test_unserialisable_payment_input_is_a_validation_error(
    http: LoggedHttpClient, merchant: MerchantAccount, body: str
) -> None:
    _expect_validation_error(http, "/payments", body, merchant.token)


@pytest.mark.regression
@requirement("MERCH-CREATE")
@allure.title("A merchant name with a lone surrogate is a validation error")
def test_unserialisable_merchant_name_is_a_validation_error(
    http: LoggedHttpClient, admin_api: MerchantsApi, admin_token: str
) -> None:
    body = r'{"name": "\ud800", "email": "s@lab.test", "password": "long-enough-pw"}'

    _expect_validation_error(http, "/merchants", body, admin_token)


@pytest.mark.regression
@requirement("AUTH-LOGIN")
@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"email": "a@lab.test", "password": "hunter2-" * 20}, id="too-long"),
        pytest.param({"password": "hunter2-hunter2"}, id="email-missing"),
    ],
)
@allure.title("A rejected login does not repeat the password: {param_id}")
def test_rejected_login_does_not_repeat_the_password(
    http: LoggedHttpClient, body: dict[str, str]
) -> None:
    raw = http.request("POST", "/auth/login", json_body=body)

    parse(raw, None).expect_error(422, "validation_error")
    assert "hunter2" not in raw.text


@pytest.mark.regression
@requirement("MERCH-CREATE")
@allure.title("A rejected merchant does not repeat the password")
def test_rejected_merchant_does_not_repeat_the_password(
    admin_api: MerchantsApi,
) -> None:
    response = admin_api.create("n", "echo@lab.test", "hunter2")  # one short of 8

    response.expect_error(422, "validation_error")
    assert "hunter2" not in response.raw.text
