"""The pages' answers to what a browser can send, checked over HTTP: no browser is needed to see
a status code, a header or the text of a page."""

import re
from collections.abc import Iterator
from datetime import UTC, datetime
from uuid import UUID, uuid4

import allure
import pytest

from tests.clients.payments_api import PaymentsApi
from tests.clients.ui import UiClient, flash_of
from tests.config import Settings
from tests.factories.merchant_factory import MerchantAccount
from tests.factories.payment_factory import PaymentFactory
from tests.models.payments import PaymentStatus
from tests.utils.allure_links import area, requirement
from tests.utils.db import Database
from tests.utils.parallel import run_together

pytestmark = [pytest.mark.ui, pytest.mark.regression, area("UI over HTTP")]

CHANGED = (
    "error|The payment has changed since this page was opened. Check the amount and try again."
)
NOT_FOUND = "error|Payment not found"


def _new_payment(**overrides: str) -> dict[str, str]:
    fields = {
        "amount": "700",
        "currency": "UAH",
        "description": "",
        "card_token": "tok_success",
        "idempotency_key": str(uuid4()),
    }
    return {**fields, **overrides}


# --- refunds ---------------------------------------------------------------------------------


@requirement("PAY-REFUND")
@allure.title("Two posts of one rendered refund form make one refund")
def test_two_posts_of_one_rendered_refund_form_make_one_refund(
    merchant_ui: UiClient, api: PaymentsApi, payment_factory: PaymentFactory
) -> None:
    payment = payment_factory.create(PaymentStatus.CAPTURED, amount=2000)
    page = merchant_ui.get(f"/ui/payments/{payment.id}")
    rendered = re.search(r'name="refunded_amount" value="(\d+)"', page.text)
    form = {"amount": "500", "refunded_amount": rendered.group(1) if rendered else ""}

    def submit():
        return merchant_ui.post(f"/ui/payments/{payment.id}/refund", form)

    answers = run_together([submit, submit])

    assert sorted(flash_of(a) for a in answers) == [CHANGED, "success|Refund created"]
    assert api.get(payment.id).expect(200).refunded_amount == 500


# --- crafted and odd input -------------------------------------------------------------------


@requirement("PAY-LIST")
@allure.title("The last possible day as the upper date filter lists the payments")
def test_last_possible_day_as_the_upper_date_filter(
    merchant_ui: UiClient, payment_factory: PaymentFactory
) -> None:
    payment = payment_factory.create()

    page = merchant_ui.get("/ui/payments?created_to=9999-12-31")

    assert page.status_code == 200, page.text
    assert f"payment-row-{payment.id}" in page.text


@requirement("AUTH-LOGIN")
@pytest.mark.parametrize(
    "fields",
    [
        {"email": "a\x00@lab.test", "password": "x"},
        {"email": "a@lab.test", "password": "a\x00b"},
        {},
    ],
    ids=["nul-in-email", "nul-in-password", "no-fields"],
)
@allure.title("A login post that cannot match anyone gets the normal answer: {param_id}")
def test_login_post_that_cannot_match_gets_the_normal_answer(
    anonymous_ui: UiClient, fields: dict[str, str]
) -> None:
    answer = anonymous_ui.post("/ui/login", fields)

    assert (answer.status_code, answer.headers.get("location")) == (303, "/ui/login"), answer.text
    assert flash_of(answer) == "error|Invalid email or password"


@requirement("AUTH-LOGIN")
@allure.title("The email is not case sensitive on the login form")
def test_email_is_not_case_sensitive_on_the_login_form(
    anonymous_ui: UiClient, merchant: MerchantAccount
) -> None:
    fields = {"email": merchant.email.upper(), "password": merchant.password}

    answer = anonymous_ui.post("/ui/login", fields)

    assert answer.headers.get("location") == "/ui/payments", flash_of(answer)


@requirement("PAY-IDEMP")
@pytest.mark.parametrize("key", ["", "a\x00b", "k" * 256], ids=["empty", "nul", "256-chars"])
@allure.title("A payment form with an unusable idempotency key creates nothing: {param_id}")
def test_unusable_idempotency_key_creates_nothing(
    merchant_ui: UiClient, api: PaymentsApi, key: str
) -> None:
    page = merchant_ui.post("/ui/payments/new", _new_payment(idempotency_key=key))

    assert page.status_code == 200, page.text
    assert "Check the amount, currency and card token" in page.text
    assert f'name="idempotency_key" value="{key}"' not in page.text  # a usable one instead
    assert api.list_payments().expect(200).total == 0


NOT_WHOLE_NUMBERS = ["1_000", "+5", "\u0661\u0662"]  # the last one is Arabic-Indic "12"
# int() itself refuses more than 4300 digits; both sizes must stay a form error.
TOO_LARGE = ["9" * 20, "9" * 5000]


@requirement("PAY-CREATE")
@pytest.mark.parametrize("amount", NOT_WHOLE_NUMBERS, ids=["underscore", "plus", "arabic"])
@allure.title("The payment form accepts ASCII digits only: {param_id}")
def test_payment_form_accepts_ascii_digits_only(
    merchant_ui: UiClient, api: PaymentsApi, amount: str
) -> None:
    page = merchant_ui.post("/ui/payments/new", _new_payment(amount=amount))

    assert "Amount must be a whole number" in page.text
    assert api.list_payments().expect(200).total == 0


@requirement("PAY-REFUND")
@pytest.mark.parametrize("amount", NOT_WHOLE_NUMBERS, ids=["underscore", "plus", "arabic"])
@allure.title("The refund form accepts ASCII digits only: {param_id}")
def test_refund_form_accepts_ascii_digits_only(
    merchant_ui: UiClient, api: PaymentsApi, payment_factory: PaymentFactory, amount: str
) -> None:
    payment = payment_factory.create(PaymentStatus.CAPTURED, amount=2000)

    answer = merchant_ui.post(
        f"/ui/payments/{payment.id}/refund", {"amount": amount, "refunded_amount": "0"}
    )

    assert flash_of(answer) == "error|Enter the refund amount in minor units"
    assert api.get(payment.id).expect(200).refunded_amount == 0


@requirement("PAY-CREATE")
@allure.title("Spaces around the amount are fine")
def test_spaces_around_the_amount_are_fine(merchant_ui: UiClient, api: PaymentsApi) -> None:
    merchant_ui.post("/ui/payments/new", _new_payment(amount=" 700 "))

    assert [p.amount for p in api.list_payments().expect(200).items] == [700]


@requirement("PAY-CREATE")
@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("amount", "12.50", "Amount must be a whole number"),
        ("currency", "GBP", "Currency must be one of"),
        ("description", "d" * 256, "Description must be at most 255 characters"),
        ("card_token", "", "Card token must be 1 to 64 characters"),
    ],
    ids=["amount", "currency", "description", "card-token"],
)
@allure.title("A refused payment form names the field and keeps what was typed: {param_id}")
def test_refused_payment_form_names_the_field_and_keeps_the_values(
    merchant_ui: UiClient, field: str, value: str, message: str
) -> None:
    fields = _new_payment(currency="EUR", description="keep me", card_token="tok_keep")
    fields[field] = value

    page = merchant_ui.post("/ui/payments/new", fields)

    assert message in page.text
    assert f'name="amount" required inputmode="numeric" value="{fields["amount"]}"' in page.text
    assert f'name="description" maxlength="255" value="{fields["description"]}"' in page.text
    assert f'name="card_token" required value="{fields["card_token"]}"' in page.text
    if field != "currency":
        assert '<option value="EUR" selected>' in page.text
    # Nothing was stored under the key, so the corrected form still makes one payment only.
    assert f'name="idempotency_key" value="{fields["idempotency_key"]}"' in page.text


@requirement("PAY-IDEMP")
@allure.title("A used form sent with other values is refused and gets a new key")
def test_used_form_sent_with_other_values_gets_a_new_key(
    merchant_ui: UiClient, api: PaymentsApi
) -> None:
    fields = _new_payment()
    merchant_ui.post("/ui/payments/new", fields)

    page = merchant_ui.post("/ui/payments/new", {**fields, "amount": "800"})

    assert "This form was already used for a payment" in page.text
    assert 'value="800"' in page.text
    assert fields["idempotency_key"] not in page.text
    assert [p.amount for p in api.list_payments().expect(200).items] == [700]


@pytest.mark.parametrize("amount", ["0", *TOO_LARGE], ids=["zero", "20-digits", "5000-digits"])
@requirement("PAY-CREATE")
@allure.title("An amount out of range is a form error: {param_id}")
def test_amount_out_of_range_is_a_form_error(
    merchant_ui: UiClient, api: PaymentsApi, amount: str
) -> None:
    page = merchant_ui.post("/ui/payments/new", _new_payment(amount=amount))

    assert page.status_code == 200, page.text
    assert "Amount must be a whole number of minor units from 1 to" in page.text
    assert api.list_payments().expect(200).total == 0


@requirement("PAY-REFUND")
@pytest.mark.parametrize("amount", TOO_LARGE, ids=["20-digits", "5000-digits"])
@allure.title("A huge refund amount is a form error: {param_id}")
def test_huge_refund_amount_is_a_form_error(
    merchant_ui: UiClient, api: PaymentsApi, payment_factory: PaymentFactory, amount: str
) -> None:
    payment = payment_factory.create(PaymentStatus.CAPTURED)

    answer = merchant_ui.post(
        f"/ui/payments/{payment.id}/refund", {"amount": amount, "refunded_amount": "0"}
    )

    assert flash_of(answer) == "error|Enter the refund amount in minor units"
    assert api.get(payment.id).expect(200).refunded_amount == 0


# --- missing fields, bad addresses -----------------------------------------------------------


@requirement("PAY-CREATE")
@allure.title("A payment post without fields gets the form back with an error")
def test_payment_post_without_fields(merchant_ui: UiClient) -> None:
    page = merchant_ui.post("/ui/payments/new")

    assert page.status_code == 200, page.text
    assert 'data-testid="flash-error"' in page.text


@requirement("PAY-REFUND")
@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({}, "error|Enter the refund amount in minor units"),
        (
            {"amount": "100"},
            "error|The refund form was incomplete. Check the amount and try again.",
        ),
    ],
    ids=["no-fields", "no-refunded-amount"],
)
@allure.title("A refund post with a missing field refunds nothing: {param_id}")
def test_refund_post_with_a_missing_field(
    merchant_ui: UiClient,
    api: PaymentsApi,
    payment_factory: PaymentFactory,
    fields: dict[str, str],
    message: str,
) -> None:
    payment = payment_factory.create(PaymentStatus.CAPTURED)

    answer = merchant_ui.post(f"/ui/payments/{payment.id}/refund", fields)

    assert flash_of(answer) == message
    assert api.get(payment.id).expect(200).refunded_amount == 0


@requirement("AUTH-LOGIN")
@allure.title("A verification post without a usable code is a wrong code")
def test_verification_post_without_a_usable_code(
    anonymous_ui: UiClient, settings: Settings
) -> None:
    anonymous_ui.post(
        "/ui/login", {"email": settings.admin_email, "password": settings.admin_password}
    )

    missing = anonymous_ui.post("/ui/2fa")
    nul = anonymous_ui.post("/ui/2fa", {"code": "12\x003456"})

    assert [flash_of(a) for a in (missing, nul)] == ["error|Wrong verification code"] * 2


@requirement("PAY-ACCESS")
@allure.title("An address that is not a payment id behaves like an unknown payment")
def test_address_that_is_not_a_payment_id(merchant_ui: UiClient) -> None:
    page = merchant_ui.get("/ui/payments/not-a-uuid")
    refund = merchant_ui.post("/ui/payments/not-a-uuid/refund", {"amount": "1"})
    status = merchant_ui.get("/ui/payments/not-a-uuid/status")

    for answer in (page, refund):
        assert (answer.status_code, answer.headers.get("location")) == (303, "/ui/payments")
        assert flash_of(answer) == NOT_FOUND
    assert (status.status_code, status.json()["code"]) == (404, "payment_not_found")


@requirement("PAY-LIST")
@pytest.mark.parametrize(
    ("method", "path", "status", "heading"),
    [
        ("GET", "/ui/no-such-page", 404, "Page not found"),
        ("GET", "/ui/logout", 405, "Method not allowed"),
    ],
    ids=["unknown-path", "wrong-method"],
)
@allure.title("A bad address under /ui answers with a page: {param_id}")
def test_bad_address_under_ui_answers_with_a_page(
    anonymous_ui: UiClient, method: str, path: str, status: int, heading: str
) -> None:
    page = anonymous_ui.request(method, path)

    assert page.status_code == status
    assert page.headers["content-type"].startswith("text/html")
    assert f"<h1>{heading}</h1>" in page.text
    assert 'data-testid="header"' in page.text


@requirement("AUTH-LOGIN")
@allure.title("A file sent in place of a form field answers with a page")
def test_file_in_place_of_a_form_field_answers_with_a_page(anonymous_ui: UiClient) -> None:
    page = anonymous_ui.post("/ui/login", files={"email": ("email.txt", b"x")})

    assert page.status_code == 422
    assert "<h1>Something went wrong</h1>" in page.text


@requirement("PAY-LIST")
@allure.title("A bad address outside /ui still answers with JSON")
def test_bad_address_outside_ui_answers_with_json(anonymous_ui: UiClient) -> None:
    answer = anonymous_ui.get("/no-such-page")

    assert (answer.status_code, answer.json()["code"]) == (404, "not_found")


# --- what the pages say ----------------------------------------------------------------------


@requirement("PAY-REFUND")
@allure.title("A fully refunded payment says so")
def test_fully_refunded_payment_says_so(
    merchant_ui: UiClient, payment_factory: PaymentFactory
) -> None:
    payment = payment_factory.create(PaymentStatus.REFUNDED)

    page = merchant_ui.get(f"/ui/payments/{payment.id}")

    assert "This payment is fully refunded." in page.text


@requirement("PAY-LIST")
@allure.title("The column with the payment links has a name")
def test_column_with_the_payment_links_has_a_name(
    merchant_ui: UiClient, payment_factory: PaymentFactory
) -> None:
    payment_factory.create()

    page = merchant_ui.get("/ui/payments")

    assert '<th aria-label="Details"></th>' in page.text


# --- what the browser may keep, and what the admin is told -----------------------------------


@requirement("AUTH-LOGIN")
@pytest.mark.parametrize(
    "path",
    ["/ui/login", "/ui/payments", "/ui/payments/new", "/ui/payments/{id}", "/ui/no-such-page"],
)
@allure.title("The browser is told not to keep {path}")
def test_browser_is_told_not_to_keep_the_page(
    merchant_ui: UiClient, payment_factory: PaymentFactory, path: str
) -> None:
    payment = payment_factory.create()

    page = merchant_ui.get(path.format(id=payment.id))

    assert page.headers.get("cache-control") == "no-store"


@pytest.fixture
def older_merchants(db: Database) -> Iterator[list[UUID]]:
    """51 merchants dated in the past, written by SQL on purpose: created through the API they
    would be the newest ones and push other tests' merchants off the admin's list."""
    ids = [uuid4() for _ in range(51)]
    then = datetime(2000, 1, 1, tzinfo=UTC)
    db.execute(
        "INSERT INTO merchants (id, name, email, created_at) "
        "SELECT id, 'old ' || id, id || '@lab.test', %s FROM unnest(%s::uuid[]) AS id",
        (then, ids),
    )
    yield ids
    db.execute("DELETE FROM merchants WHERE id = ANY(%s)", (ids,))


@pytest.mark.destructive
@requirement("MERCH-CREATE")
@allure.title("The admin's list shows the newest 50 merchants and says so")
def test_admin_list_says_when_it_is_cut(admin_ui: UiClient, older_merchants: list[UUID]) -> None:
    page = admin_ui.get("/ui/payments")

    assert page.text.count('data-testid="merchant-row-') == 50
    assert "Showing the newest 50 merchants." in page.text
