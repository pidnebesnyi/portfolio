"""A merchant deleted while their payment request is in flight."""

from concurrent.futures import ThreadPoolExecutor

import allure
import pytest

from tests.factories.merchant_factory import MerchantAccount
from tests.utils.allure_links import area, requirement
from tests.utils.db import Database
from tests.utils.waiting import eventually

pytestmark = [pytest.mark.db, area("Merchants (admin)"), requirement("MERCH-DELETE")]


@pytest.mark.regression
@allure.title("A payment that loses the race with its merchant's deletion is unauthorized")
def test_payment_during_merchant_deletion_is_unauthorized(
    merchant: MerchantAccount, db: Database
) -> None:
    # The uncommitted delete is invisible to the token check, so the request goes on until its
    # insert waits for the merchant row; the commit then takes the merchant from under it.
    held = db.holding("DELETE FROM merchants WHERE id = %s", (merchant.id,))
    with ThreadPoolExecutor(max_workers=1) as pool, held as is_waited_on:
        answer = pool.submit(merchant.api.create)
        eventually(lambda: is_waited_on() or None, describe="the payment waits on the delete")

    answer.result().expect_error(401, "invalid_token")
