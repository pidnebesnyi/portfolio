"""The error statuses the document declares are the ones each operation can really return.

A status declared but impossible misleads integrators, and shows in the API coverage report as a
gap no test can close. 400 is only possible where there is a JSON body to parse (or, for payment
creation, an Idempotency-Key header).
"""

from typing import Any

import allure
import pytest

from tests.utils.allure_links import area, requirement
from tests.utils.api_coverage import declared_operations

pytestmark = [area("API contract"), requirement("API-CONTRACT")]

ERRORS = {
    "GET /health": "503",
    "POST /auth/login": "400 401 422",
    "POST /auth/2fa": "400 401 422",
    "POST /merchants": "400 401 403 409 422",
    "GET /merchants": "401 403 422",
    "DELETE /merchants/{merchant_id}": "401 403 404 422",
    "POST /payments": "400 401 403 409 422",
    "GET /payments": "401 403 422",
    "GET /payments/{payment_id}": "401 403 404 422",
    "POST /payments/{payment_id}/authorize": "401 403 404 409 422",
    "POST /payments/{payment_id}/capture": "401 403 404 409 422",
    "POST /payments/{payment_id}/void": "401 403 404 409 422",
    "POST /payments/{payment_id}/refunds": "400 401 403 404 409 422",
}


@pytest.mark.regression
@allure.title("Each operation declares only the error statuses it can return")
def test_each_operation_declares_only_possible_errors(openapi_spec: dict[str, Any]) -> None:
    declared = {
        f"{method} {path}": " ".join(code for code in codes if code >= "400")
        for (method, path), codes in declared_operations(openapi_spec).items()
    }

    assert declared == ERRORS
