"""Helper shared by the SQL checks.

Each test builds its data through the API for its own merchant and queries only that merchant's
rows, so the checks stay valid while other tests (and xdist workers) write to the same database.
"""

import allure

from tests.utils.db import Database, Params


def assert_no_rows(db: Database, sql: str, params: Params, why: str) -> None:
    """Run a 'violations' query: the invariant holds when it returns nothing."""
    rows = db.fetch_all(sql, params)
    assert not rows, f"{why}: {rows}"


def assert_same(differences: list[str]) -> None:
    """No differences; otherwise the list is attached to the report and is the failure message."""
    text = "\n".join(differences)
    if differences:
        allure.attach(text, name="differences", attachment_type=allure.attachment_type.TEXT)
    assert not differences, f"API and database differ:\n{text}"
