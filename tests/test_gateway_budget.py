"""Real restricted PostgreSQL reservation proof; isolated synthetic database only."""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException

from app.gateway_budget import reserve_budget
from app.integration_records import TenantStore


@unittest.skipUnless(os.environ.get("ORQEVIA_GATEWAY_BUDGET_CI") == "1", "disposable database only")
class GatewayBudgetTests(unittest.TestCase):
    def test_atomic_lifetime_caps_replays_and_fail_closed_database(self):
        import psycopg
        from psycopg import sql

        def admin():
            return psycopg.connect(
                host="127.0.0.1",
                port=55432,
                dbname="orqevia_integration_quota",
                user="oq_quota_ci_admin",
                password=os.environ["ORQEVIA_INTEGRATION_QUOTA_CI_ADMIN_PASSWORD"],
            )

        password = os.environ["ORQEVIA_GATEWAY_BUDGET_PASSWORD"]
        with admin() as connection:
            connection.execute(Path("deploy/staging/gateway-budget.sql").read_text())
            connection.execute(
                sql.SQL(
                    "CREATE ROLE oq_gateway_budget_runtime LOGIN PASSWORD {} NOSUPERUSER "
                    "NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS"
                ).format(sql.Literal(password))
            )
            connection.execute("GRANT USAGE ON SCHEMA orqevia_gateway_budget TO oq_gateway_budget_runtime")
            connection.execute(
                "GRANT EXECUTE ON FUNCTION orqevia_gateway_budget.reserve(uuid, uuid, text) TO oq_gateway_budget_runtime"
            )

        stores = [TenantStore(uuid4(), Path("/unused-synthetic-path")) for _ in range(4)]
        binding = "a" * 64
        request = uuid4()

        def attempt(store, request_id):
            try:
                return reserve_budget(store, request_id, binding)
            except HTTPException as error:
                if error.status_code != 429:
                    raise
                return "EXHAUSTED"

        with patch.dict(os.environ, {"ORQEVIA_GATEWAY_BUDGET_MODE": "local-staging"}):
            with ThreadPoolExecutor(max_workers=8) as pool:
                replays = list(pool.map(lambda _: attempt(stores[0], request), range(20)))
                self.assertEqual(replays.count("RESERVED"), 1)
                self.assertEqual(replays.count("REPLAY"), 19)
                requests = list(pool.map(lambda _: attempt(stores[0], uuid4()), range(20)))
                self.assertEqual(requests.count("RESERVED"), 2)
                self.assertEqual(requests.count("EXHAUSTED"), 18)
                requests = list(pool.map(lambda i: attempt(stores[1 + i % 3], uuid4()), range(60)))
                self.assertEqual(requests.count("RESERVED"), 7)
                self.assertEqual(requests.count("EXHAUSTED"), 53)
            self.assertEqual(reserve_budget(stores[0], request, binding), "REPLAY")
            with self.assertRaises(HTTPException) as conflict:
                reserve_budget(stores[0], request, "b" * 64)
            self.assertEqual(conflict.exception.status_code, 409)
            with patch.dict(os.environ, {"ORQEVIA_GATEWAY_BUDGET_PASSWORD": "incorrect-synthetic-password"}):
                with self.assertRaises(HTTPException) as failure:
                    reserve_budget(stores[0], uuid4(), binding)
                self.assertEqual(failure.exception.status_code, 503)
                self.assertEqual(failure.exception.detail, "gateway budget unavailable")
        with admin() as connection:
            counts = connection.execute(
                "SELECT tenant_id, count(*), sum(micro_usd) FROM orqevia_gateway_budget.reservation GROUP BY tenant_id"
            ).fetchall()
            self.assertEqual(sum(row[1] for row in counts), 10)
            self.assertEqual(sum(row[2] for row in counts), 100000)
            self.assertTrue(all(1 <= row[1] <= 3 for row in counts))
        for statement in (
            "SELECT * FROM orqevia_gateway_budget.reservation",
            "DELETE FROM orqevia_gateway_budget.reservation",
            "UPDATE orqevia_gateway_budget.guard SET id=1",
        ):
            with psycopg.connect(
                host="127.0.0.1",
                port=55432,
                dbname="orqevia_integration_quota",
                user="oq_gateway_budget_runtime",
                password=password,
                autocommit=True,
            ) as connection:
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    connection.execute(statement)
        print("GATEWAY_BUDGET: 10 durable reservations, 100000 micro-USD, replay and restricted role PASS")
