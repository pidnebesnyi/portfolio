"""What only a browser can show: a double click, the back button, the width of a page."""

import allure
import pytest
from playwright.sync_api import Page, expect

from tests.clients.payments_api import PaymentsApi
from tests.factories.merchant_factory import MerchantFactory
from tests.factories.payment_factory import PaymentFactory
from tests.models.payments import PaymentStatus
from tests.pages.admin_page import AdminPage
from tests.pages.login_page import LoginPage
from tests.pages.payment_detail_page import PaymentDetailPage
from tests.pages.payments_page import PaymentsPage
from tests.utils.allure_links import area, requirement

pytestmark = [pytest.mark.ui, pytest.mark.regression, area("UI edge cases")]

WIDTHS = [320, 1280]
LONG_WORD = "W" * 255


@requirement("PAY-REFUND")
@allure.title("A second click on Refund sends nothing, and a restored page can send again")
def test_second_click_on_refund_sends_nothing(
    merchant_page: Page, payment_factory: PaymentFactory
) -> None:
    payment = payment_factory.create(PaymentStatus.CAPTURED, amount=2000)
    detail = PaymentDetailPage(merchant_page, payment.id)
    detail.open()
    # Stands for a server that has not answered yet: submits are counted and go nowhere. Holding
    # the request with page.route instead leaves a navigation pending that Playwright hangs on.
    detail.refund_form.evaluate(
        "form => form.addEventListener('submit', event => {"
        " form.dataset.sent = Number(form.dataset.sent || 0) + 1; event.preventDefault(); })"
    )
    detail.refund_amount.fill("500")

    detail.refund_submit.click()
    expect(detail.refund_submit).to_be_disabled()
    detail.refund_submit.click(force=True)  # the impatient second click

    expect(detail.refund_form).to_have_attribute("data-sent", "1")
    # What the browser fires on a page it restores; no-store keeps Chromium from doing it here.
    merchant_page.evaluate("dispatchEvent(new PageTransitionEvent('pageshow'))")
    expect(detail.refund_submit).to_be_enabled()


@requirement("PAY-REFRESH")
@allure.title("A refreshed status that differs from the page's asks for a reload")
def test_changed_status_asks_for_a_reload(
    merchant_page: Page, payment_factory: PaymentFactory
) -> None:
    payment = payment_factory.create(PaymentStatus.AUTHORIZED)
    detail = PaymentDetailPage(merchant_page, payment.id)
    detail.open()
    with merchant_page.expect_response("**/status"):
        detail.refresh_status()
    expect(detail.refresh_button).to_be_enabled()
    expect(detail.status_changed).to_be_hidden()  # same status, nothing to say

    payment_factory.api.capture(payment.id).expect(200)
    detail.refresh_status()

    expect(detail.status_changed).to_have_text(
        "The status has changed. Reload the page to see the current actions."
    )
    detail.status_changed.get_by_role("link", name="Reload the page").click()
    expect(detail.refund_form).to_be_visible()
    expect(detail.status_changed).to_be_hidden()


@requirement("AUTH-LOGIN")
@allure.title("The back button after logging out shows no payments")
def test_back_after_logout_shows_no_payments(
    merchant_page: Page, payment_factory: PaymentFactory
) -> None:
    payment_factory.create()
    payments = PaymentsPage(merchant_page)
    payments.open()
    expect(payments.rows).to_have_count(1)
    payments.log_out()
    LoginPage(merchant_page).expect_loaded()

    merchant_page.go_back()

    LoginPage(merchant_page).expect_loaded()
    expect(payments.rows).to_have_count(0)


def _overflow(page: Page, selector: str) -> int:
    """Pixels by which the element's content is wider than the element."""
    return page.locator(selector).evaluate("e => e.scrollWidth - e.clientWidth")


@requirement("PAY-LIST")
@pytest.mark.parametrize("width", WIDTHS)
@allure.title("A long unbroken description does not widen the pages at {width} px")
def test_long_description_does_not_widen_the_pages(
    merchant_page: Page, api: PaymentsApi, width: int
) -> None:
    payment = api.create(description=LONG_WORD).expect(201)
    merchant_page.set_viewport_size({"width": width, "height": 800})

    for screen in (PaymentsPage(merchant_page), PaymentDetailPage(merchant_page, payment.id)):
        screen.open()

        assert _overflow(merchant_page, "html") == 0
        if width == 1280:  # on a desktop the text wraps: nothing to scroll sideways at all
            assert _overflow(merchant_page, "main") == 0


@requirement("PAY-LIST")
@pytest.mark.parametrize("width", WIDTHS)
@allure.title("An ordinary payment list fits the screen at {width} px")
def test_ordinary_payment_list_fits_the_screen(
    merchant_page: Page, payment_factory: PaymentFactory, width: int
) -> None:
    payment_factory.create(PaymentStatus.PARTIALLY_REFUNDED, amount=100_000_000)
    merchant_page.set_viewport_size({"width": width, "height": 800})

    PaymentsPage(merchant_page).open()

    assert _overflow(merchant_page, "html") == 0


@requirement("MERCH-CREATE")
@pytest.mark.parametrize("width", WIDTHS)
@allure.title("A long merchant name does not widen the admin's page at {width} px")
def test_long_merchant_name_does_not_widen_the_admin_page(
    admin_page: Page, merchant_factory: MerchantFactory, width: int
) -> None:
    merchant = merchant_factory.create("w" * 80)
    admin_page.set_viewport_size({"width": width, "height": 800})
    admin = AdminPage(admin_page)

    admin.open()

    expect(admin.merchant_row(merchant.id)).to_be_visible()
    assert _overflow(admin_page, "html") == 0
    if width == 1280:
        assert _overflow(admin_page, "main") == 0
