"""Direct database access for verification and cleanup. Every query is attached to Allure."""

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import allure
import psycopg
from psycopg.rows import dict_row

from tests.clients.http import mask_json
from tests.utils import evidence
from tests.utils.environment import check_write, db_connect_options

# A result longer than this is cut in the attachment only (the test still sees every row).
MAX_ATTACHED_ROWS = 50

# Positional (%s) or named (%(name)s) placeholders; values are never formatted into the SQL text.
Params = tuple[Any, ...] | dict[str, Any]


class Database:
    """One short-lived connection per call, so no transaction is ever left open between tests."""

    def __init__(self, dsn: str, target_env: str) -> None:
        self._dsn = dsn
        self._target_env = target_env

    def fetch_all(self, sql: str, params: Params = ()) -> list[dict[str, Any]]:
        with allure.step("SQL query"):
            allure.attach(sql.strip(), name="sql", attachment_type=allure.attachment_type.TEXT)
            if params:
                allure.attach(
                    repr(params), name="params", attachment_type=allure.attachment_type.TEXT
                )
            with psycopg.connect(
                self._dsn,
                row_factory=dict_row,
                autocommit=True,
                **db_connect_options(self._target_env),
            ) as conn:
                rows = conn.execute(sql, params).fetchall()
            result = json.dumps(mask_json(rows[:MAX_ATTACHED_ROWS]), indent=2, default=str)
            allure.attach(
                result,
                name=f"result ({len(rows)} rows)",
                attachment_type=allure.attachment_type.JSON,
            )
            evidence.record_sql(sql.strip(), f"{len(rows)} rows\n{result}")
            return rows

    def fetch_value(self, sql: str, params: Params = ()) -> Any:
        rows = self.fetch_all(sql, params)
        assert len(rows) == 1, f"expected exactly one row, got {len(rows)}"
        return next(iter(rows[0].values()))

    @contextmanager
    def holding(self, sql: str, params: Params = ()) -> Iterator[Callable[[], bool]]:
        """Run one statement and keep its transaction open for the block, then commit it
        (roll back if the block fails). Yields a probe: is another session waiting on it?"""
        check_write(self._target_env, "SQL statement")
        waiting = (
            "SELECT count(*) FROM pg_locks "
            "WHERE NOT granted AND pg_backend_pid() = ANY(pg_blocking_pids(pid))"
        )
        allure.attach(sql.strip(), name="held sql", attachment_type=allure.attachment_type.TEXT)
        with psycopg.connect(self._dsn) as conn:
            conn.execute(sql, params)
            yield lambda: conn.execute(waiting).fetchall()[0][0] > 0

    def execute(self, sql: str, params: Params = ()) -> None:
        check_write(self._target_env, "SQL statement")
        with allure.step("SQL statement"):
            allure.attach(sql.strip(), name="sql", attachment_type=allure.attachment_type.TEXT)
            with psycopg.connect(self._dsn, autocommit=True) as conn:
                conn.execute(sql, params)
