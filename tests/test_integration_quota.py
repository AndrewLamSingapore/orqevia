"""Real PostgreSQL admission through the existing integration routers in CI."""

import asyncio
from contextlib import asynccontextmanager
import hashlib
import json
import os
from pathlib import Path
import secrets
import ssl
import threading
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi import FastAPI

from app import portal_api, velyqua_api


@asynccontextmanager
async def clients_for(application):
    if os.environ.get("ORQEVIA_INTEGRATION_QUOTA_TLS_CI") != "1":
        async with (
            httpx.AsyncClient(transport=httpx.ASGITransport(app=application()), base_url="http://fixture") as one,
            httpx.AsyncClient(transport=httpx.ASGITransport(app=application()), base_url="http://fixture") as two,
        ):
            yield one, two
        return

    import uvicorn

    servers = []
    threads = []
    try:
        for port in (18081, 18082):
            app = application()

            @app.middleware("http")
            async def mark_instance(request, call_next, fixture_port=port):
                response = await call_next(request)
                response.headers["X-Fixture-Instance"] = str(fixture_port)
                return response

            server = uvicorn.Server(
                uvicorn.Config(app, host="127.0.0.1", port=port, access_log=False, proxy_headers=False)
            )
            thread = threading.Thread(target=server.run, daemon=True)
            servers.append(server)
            threads.append(thread)
            thread.start()
        for _ in range(200):
            if all(server.started for server in servers):
                break
            if any(not thread.is_alive() for thread in threads):
                raise RuntimeError("Staging HTTP listener failed")
            await asyncio.sleep(0.05)
        else:
            raise RuntimeError("Staging HTTP listener startup timeout")

        trust = ssl.create_default_context(cafile=os.environ["ORQEVIA_INTEGRATION_TLS_CA"])
        async with (
            httpx.AsyncClient(base_url="https://127.0.0.1:18443", verify=trust, trust_env=False) as one,
            httpx.AsyncClient(base_url="https://127.0.0.1:18443", verify=trust, trust_env=False) as two,
        ):
            denied_path = await one.get("/fixture/not-exposed")
            if denied_path.status_code != 404 or "X-Fixture-Instance" in denied_path.headers:
                raise RuntimeError("Staging ingress route isolation failed")
            yield one, two
    finally:
        for server in servers:
            server.should_exit = True
        for thread in threads:
            await asyncio.to_thread(thread.join, 10)


@unittest.skipUnless(os.environ.get("ORQEVIA_INTEGRATION_QUOTA_CI") == "1", "disposable database only")
class IntegrationQuotaTests(unittest.IsolatedAsyncioTestCase):
    async def test_actual_router_durable_quota_and_failure_boundaries(self):
        import psycopg

        def admin():
            return psycopg.connect(
                host="127.0.0.1",
                port=55432,
                dbname="orqevia_integration_quota",
                user="oq_quota_ci_admin",
                password=os.environ["ORQEVIA_INTEGRATION_QUOTA_CI_ADMIN_PASSWORD"],
            )

        password = os.environ["ORQEVIA_INTEGRATION_QUOTA_PASSWORD"]
        with admin() as conn:
            conn.execute(Path("deploy/staging/integration-quota.sql").read_text())
            from psycopg import sql

            conn.execute(
                sql.SQL(
                    "CREATE ROLE oq_integration_quota_runtime LOGIN PASSWORD {} NOSUPERUSER "
                    "NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS"
                ).format(sql.Literal(password))
            )
            conn.execute("GRANT USAGE ON SCHEMA orqevia_integration_quota TO oq_integration_quota_runtime")
            conn.execute(
                "GRANT EXECUTE ON FUNCTION orqevia_integration_quota.admit(uuid) TO oq_integration_quota_runtime"
            )
        identities = [uuid4(), uuid4(), uuid4()]
        tokens = [secrets.token_urlsafe(32) for _ in identities]
        records = [
            {
                "client_id": str(identity),
                "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
                "scopes": ["evidence"] if i < 2 else ["portal"],
            }
            for i, (identity, token) in enumerate(zip(identities, tokens))
        ]

        def headers(index):
            return {"Authorization": "Bearer " + tokens[index], "X-Client-ID": str(identities[1])}

        def application():
            app = FastAPI()
            app.include_router(portal_api.router)
            app.include_router(velyqua_api.router)
            return app

        path = "/api/integrations/portal/results/flush"
        with (
            patch.dict(
                os.environ,
                {
                    "ORQEVIA_INTEGRATION_AUTH_MODE": "scoped",
                    "ORQEVIA_INTEGRATION_TOKEN": "",
                    "ORQEVIA_INTEGRATION_CLIENTS_JSON": json.dumps(records),
                    "ORQEVIA_INTEGRATION_QUOTA_MODE": "local-staging",
                },
            ),
            patch.object(velyqua_api, "deliver_pending_portal_results", return_value={"status": "fixture"}) as delivery,
        ):
            async with clients_for(application) as (one, two):
                self.assertEqual((await one.post(path)).status_code, 401)
                self.assertEqual((await one.post(path, headers=headers(2))).status_code, 403)
                delivery.assert_not_called()
                duplicate = [("Authorization", "Bearer " + tokens[0]), ("Authorization", "Bearer " + tokens[1])]
                self.assertEqual((await one.post(path, headers=duplicate)).status_code, 401)
                delivery.assert_not_called()
                gate = asyncio.Semaphore(16)

                async def request(i):
                    async with gate:
                        return await (one if i % 2 else two).post(path, headers=headers(0))

                results = await asyncio.gather(*(request(i) for i in range(100)))
                self.assertEqual(sum(r.status_code == 200 for r in results), 16)
                self.assertEqual(sum(r.status_code == 429 for r in results), 84)
                self.assertEqual(delivery.call_count, 16)
                if os.environ.get("ORQEVIA_INTEGRATION_QUOTA_TLS_CI") == "1":
                    self.assertEqual({r.headers.get("X-Fixture-Instance") for r in results}, {"18081", "18082"})
                for response in results:
                    if response.status_code == 429:
                        self.assertTrue(1 <= int(response.headers["Retry-After"]) <= 3600)
                self.assertEqual((await two.post(path, headers=headers(1))).status_code, 200)
                self.assertEqual(delivery.call_count, 17)
                with patch.dict(os.environ, {"ORQEVIA_INTEGRATION_QUOTA_PASSWORD": "incorrect-synthetic-password"}):
                    response = await one.post(path, headers=headers(1))
                    self.assertEqual(response.status_code, 503)
                    self.assertEqual(response.json(), {"detail": "integration quota unavailable"})
                self.assertEqual(delivery.call_count, 17)
        with admin() as conn:
            counts = dict(conn.execute("SELECT client_id, admitted FROM orqevia_integration_quota.counter").fetchall())
            self.assertEqual(counts, {identities[0]: 16, identities[1]: 1})
        print("ACTUAL_ROUTER_QUOTA: 16 admitted / 84 rejected; independent client and fail-closed DB error PASS")
        if os.environ.get("ORQEVIA_INTEGRATION_QUOTA_TLS_CI") == "1":
            print(
                "TLS_INGRESS: verified TLS, two real HTTP listeners, route isolation and duplicate credential denial PASS"
            )
