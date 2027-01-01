"""Real PostgreSQL admission through the existing integration routers in CI."""

import asyncio
from contextlib import ExitStack, asynccontextmanager
import hashlib
import json
import os
from pathlib import Path
import secrets
import ssl
import threading
import tempfile
import time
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


@unittest.skipUnless(os.environ.get("ORQEVIA_GATEWAY_NETWORK_CI") == "1", "disposable gateway network only")
class GatewayNetworkTests(unittest.IsolatedAsyncioTestCase):
    async def test_gateway_tls_identity_quota_and_budget_chain(self):
        import psycopg
        from psycopg import sql

        from app import gateway_qualification, gateway_receipts, integration_auth, integration_quota, integration_records
        from app.openai_deepseek_providers import DeepSeekChatProvider

        def admin():
            return psycopg.connect(
                host="127.0.0.1",
                port=55432,
                dbname="orqevia_integration_quota",
                user="oq_quota_ci_admin",
                password=os.environ["ORQEVIA_INTEGRATION_QUOTA_CI_ADMIN_PASSWORD"],
            )

        with admin() as connection:
            for schema, role, script, signature, password_key in (
                (
                    "orqevia_integration_quota",
                    "oq_integration_quota_runtime",
                    "integration-quota.sql",
                    "admit(uuid)",
                    "ORQEVIA_INTEGRATION_QUOTA_PASSWORD",
                ),
                (
                    "orqevia_gateway_budget",
                    "oq_gateway_budget_runtime",
                    "gateway-budget.sql",
                    "reserve(uuid, uuid, text)",
                    "ORQEVIA_GATEWAY_BUDGET_PASSWORD",
                ),
            ):
                connection.execute(Path("deploy/staging", script).read_text())
                connection.execute(
                    sql.SQL(
                        "CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS"
                    ).format(sql.Identifier(role), sql.Literal(os.environ[password_key]))
                )
                connection.execute(
                    sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(sql.Identifier(schema), sql.Identifier(role))
                )
                # Signature is chosen from the two fixed test tuples above, never from a request.
                connection.execute(
                    sql.SQL("GRANT EXECUTE ON FUNCTION {}.{} TO {}").format(
                        sql.Identifier(schema), sql.SQL(signature), sql.Identifier(role)
                    )
                )

        identities = [uuid4() for _ in range(16)]
        tenants = [uuid4(), uuid4()]
        tokens = [secrets.token_urlsafe(32) for _ in identities]
        now = int(time.time())
        records = [
            {
                "client_id": str(identity),
                "scopes": ["portal"] if index == 3 else ["gateway"],
                "credentials": [
                    {
                        "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
                        "not_before": now - 60,
                        "expires_at": now + 3600,
                        "revoked": False,
                    }
                ],
            }
            for index, (identity, token) in enumerate(zip(identities, tokens))
        ]
        evidence = {"source_url": "https://api-docs.deepseek.com/", "verified_at": "2026-01-01T00:00:00Z"}
        # Synthetic prices and model name; the real catalog validator runs, but no live dispatch exists.
        entry = {
            "id": "fixture",
            "provider_kind": "deepseek_chat",
            "endpoint": DeepSeekChatProvider.ENDPOINT,
            "secret_ref": DeepSeekChatProvider.SECRET_REF,
            "enabled": True,
            "qualification_status": "QUALIFIED",
            "location": "cloud",
            "capabilities": ["text_generation"],
            "model": "synthetic-model",
            "tier": "MINI",
            "context_tokens": 8192,
            "output_tokens": 128,
            "input_usd_million": "1",
            "output_usd_million": "1",
            "rate_evidence": evidence,
            "capability_evidence": evidence,
        }

        def application():
            app = FastAPI(
                docs_url=None,
                redoc_url=None,
                openapi_url=None,
                middleware=list(gateway_qualification.app.user_middleware),
            )
            app.exception_handlers.update(gateway_qualification.app.exception_handlers)
            app.include_router(gateway_qualification.app.router)
            return app

        def headers(index):
            return {"Authorization": "Bearer " + tokens[index], "X-Tenant-ID": str(tenants[0])}

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            tenant_root = root / "tenants"
            tenant_root.mkdir(mode=0o700)
            for tenant in tenants:
                (tenant_root / f"{tenant}.sqlite3").touch(mode=0o600)
            keyfile = root / "clients.json"
            keyfile.touch(mode=0o600)
            keyfile.write_text(json.dumps(records))
            catalog = root / "catalog.json"
            catalog.write_text(json.dumps({"models": [entry, {**entry, "id": "other-fixture"}]}))
            bindings = {str(identities[i]): str(tenants[0 if i < 2 else 1]) for i in range(3)}
            bindings.update({str(identities[i]): str(tenants[i % 2]) for i in range(4, 16)})
            with (
                patch.object(integration_auth, "_CLIENT_FILE", str(keyfile)),
                patch.object(integration_records, "_TENANT_ROOT", tenant_root),
                patch.dict(
                    os.environ,
                    {
                        "ORQEVIA_GATEWAY_MODE": "qualification",
                        "ORQEVIA_GATEWAY_BUDGET_MODE": "local-staging",
                        "ORQEVIA_INTEGRATION_AUTH_MODE": "scoped-file",
                        "ORQEVIA_INTEGRATION_TOKEN": "",
                        "ORQEVIA_INTEGRATION_CLIENTS_JSON": "",
                        "ORQEVIA_INTEGRATION_QUOTA_MODE": "local-staging",
                        "ORQEVIA_INTEGRATION_RECORD_MODE": "tenant-staging",
                        "ORQEVIA_INTEGRATION_TENANT_BINDINGS_JSON": json.dumps(bindings),
                        "ORQEVIA_PROVIDER_CATALOG": str(catalog),
                        "ORQEVIA_LOCAL_ONLY": "0",
                        "ORQEVIA_CHINA_CLOUD": "1",
                        "ORQEVIA_INDEPENDENT_AI": "1",
                    },
                ),
            ):
                async with clients_for(application) as (one, two):
                    path = "/v1/qualification/provider-reserve"
                    request = str(uuid4())
                    body = {
                        "provider_id": "fixture",
                        "allow_cloud": True,
                        "data_classification": "CLOUD_PERMITTED",
                        "request_id": request,
                    }
                    self.assertEqual((await one.post(path, json=body)).status_code, 401)
                    self.assertEqual((await one.post(path, json=body, headers=headers(3))).status_code, 403)
                    duplicate = [("Authorization", "Bearer " + tokens[0]), ("Authorization", "Bearer " + tokens[1])]
                    self.assertEqual((await one.post(path, json=body, headers=duplicate)).status_code, 401)
                    initial = await one.post(path, json=body, headers=headers(0))
                    self.assertEqual(initial.status_code, 200, initial.text)
                    replay = await two.post(path, json=body, headers=headers(1))
                    self.assertEqual(replay.status_code, 200, replay.text)
                    self.assertEqual(initial.json()["state"], "QUALIFICATION_RESERVED")
                    self.assertEqual(replay.json()["state"], "QUALIFICATION_REPLAY")
                    self.assertEqual(
                        {initial.headers.get("X-Fixture-Instance"), replay.headers.get("X-Fixture-Instance")},
                        {"18081", "18082"},
                    )
                    conflict = await one.post(path, json={**body, "provider_id": "other-fixture"}, headers=headers(1))
                    self.assertEqual(conflict.status_code, 409)
                    isolated = await two.post(path, json=body, headers=headers(2))
                    self.assertEqual(isolated.status_code, 200, isolated.text)
                    self.assertEqual(isolated.json()["state"], "QUALIFICATION_RESERVED")
                    for response in (initial, replay, isolated):
                        for key in ("billable", "provider_called", "execution_authorized"):
                            self.assertIs(response.json()[key], False)
                    for _ in range(2):
                        admitted = await one.post(path, json={**body, "request_id": str(uuid4())}, headers=headers(1))
                        self.assertEqual(admitted.status_code, 200, admitted.text)
                    exhausted = await two.post(path, json={**body, "request_id": str(uuid4())}, headers=headers(0))
                    self.assertEqual(exhausted.status_code, 429)
                    with patch.dict(os.environ, {"ORQEVIA_GATEWAY_BUDGET_PASSWORD": "incorrect-synthetic-password"}):
                        failure = await one.post(path, json={**body, "request_id": str(uuid4())}, headers=headers(2))
                        self.assertEqual(failure.status_code, 503)
                        self.assertEqual(failure.json(), {"detail": "gateway budget unavailable"})
                    with patch.dict(os.environ, {"ORQEVIA_INTEGRATION_QUOTA_PASSWORD": "incorrect-synthetic-password"}):
                        failure = await two.post(path, json={**body, "request_id": str(uuid4())}, headers=headers(2))
                        self.assertEqual(failure.status_code, 503)
                        self.assertEqual(failure.json(), {"detail": "integration quota unavailable"})
                    for route in ("/docs", "/api/integrations/portal/experiments", "/pwa/", "/health"):
                        response = await one.get(route, headers=headers(0))
                        self.assertEqual(response.status_code, 404)
                        self.assertNotIn("X-Fixture-Instance", response.headers)
                    calculated = await one.post(
                        "/v1/qualification/calculate",
                        json={"quantity": 800, "units_per_batch": 70},
                        headers=headers(0),
                    )
                    self.assertEqual(calculated.status_code, 200, calculated.text)
                    self.assertEqual(calculated.json()["receipt_check"]["verdict"], "VALID")
                    self.assertEqual(calculated.json()["tampered_receipt_check"]["verdict"], "INVALID")
                    # Exercise the existing durable receipt API through the same private TLS ingress.
                    receipt_path = "/v1/qualification/calculations"
                    receipt_id = str(uuid4())
                    receipt_body = {"request_id": receipt_id, "quantity": 800, "units_per_batch": 70}
                    read_path = receipt_path + "/" + receipt_id
                    oversized = json.dumps({**receipt_body, "padding": "x" * 8192}).encode()

                    async def chunks():
                        yield oversized[:4096]
                        yield oversized[4096:]

                    for content in (oversized, chunks()):
                        rejected = await one.post(
                            receipt_path,
                            content=content,
                            headers={**headers(0), "Content-Type": "application/json"},
                        )
                        self.assertEqual(rejected.status_code, 413, rejected.text)
                        self.assertEqual(rejected.json(), {"detail": "gateway request too large"})
                    self.assertEqual((await one.post(receipt_path, json=receipt_body)).status_code, 401)
                    self.assertEqual((await two.get(read_path, headers=headers(3))).status_code, 403)
                    created = await one.post(receipt_path, json=receipt_body, headers=headers(0))
                    repeated = await two.post(receipt_path, json=receipt_body, headers=headers(1))
                    self.assertEqual(created.status_code, 200)
                    self.assertEqual(repeated.status_code, 200)
                    self.assertIs(created.json()["replay"], False)
                    self.assertIs(repeated.json()["replay"], True)
                    original = created.json()["record"]
                    self.assertEqual(repeated.json()["record"], original)
                    self.assertEqual(original["result"]["batches"], 12)
                    self.assertIs(original["provider_called"], False)
                    self.assertIs(original["billable"], False)
                    self.assertEqual(
                        {created.headers.get("X-Fixture-Instance"), repeated.headers.get("X-Fixture-Instance")},
                        {"18081", "18082"},
                    )
                    fetched = await one.get(read_path, headers=headers(1))
                    self.assertEqual(fetched.status_code, 200)
                    self.assertEqual(fetched.json()["record"], original)
                    collision = await two.post(
                        receipt_path, json={**receipt_body, "quantity": 900}, headers=headers(1)
                    )
                    self.assertEqual(collision.status_code, 409)
                    self.assertEqual((await one.get(read_path, headers=headers(2))).status_code, 404)
                    separate = await two.post(
                        receipt_path, json={**receipt_body, "quantity": 900}, headers=headers(2)
                    )
                    self.assertEqual(separate.status_code, 200)
                    self.assertIs(separate.json()["replay"], False)
                    self.assertEqual(separate.json()["record"]["result"]["batches"], 13)
                    for suffix in ("/not-a-uuid", "/" + receipt_id + "/extra"):
                        denied = await one.get(receipt_path + suffix, headers=headers(0))
                        self.assertEqual(denied.status_code, 404)
                        self.assertNotIn("X-Fixture-Instance", denied.headers)
                # Both fixture listeners have stopped. Start fresh application instances
                # against the original tenant stores; this is not a host reboot.
                async with clients_for(application) as (one, two):
                    recovered = await one.get(read_path, headers=headers(0))
                    self.assertEqual(recovered.status_code, 200)
                    self.assertEqual(recovered.json()["record"], original)
                    print("GATEWAY_RECEIPT_NETWORK: TLS, replay, tenant isolation and listener restart PASS")
                    # Measure the existing authenticated read path, not model
                    # execution or production capacity. Stay within each
                    # fixture client's real hourly admission limit.
                    gate = asyncio.Semaphore(4)
                    expected_records = [original, original, separate.json()["record"]]

                    async def timed_read(index):
                        identity = index % 3
                        async with gate:
                            started = time.perf_counter()
                            response = await (one if index % 2 else two).get(
                                read_path, headers=headers(identity)
                            )
                            elapsed_ms = (time.perf_counter() - started) * 1000
                        self.assertEqual(response.status_code, 200, response.text)
                        self.assertEqual(response.json()["record"], expected_records[identity])
                        return elapsed_ms, response.headers.get("X-Fixture-Instance")

                    started = time.perf_counter()
                    measurements = await asyncio.gather(*(timed_read(i) for i in range(24)))
                    duration = time.perf_counter() - started
                    latencies = sorted(value for value, _ in measurements)
                    tls = os.environ.get("ORQEVIA_INTEGRATION_QUOTA_TLS_CI") == "1"
                    if tls:
                        self.assertEqual({instance for _, instance in measurements}, {"18081", "18082"})
                    self.assertTrue(duration > 0 and all(value >= 0 for value in latencies))

                    def percentile(percent):
                        return latencies[(len(latencies) * percent + 99) // 100 - 1]

                    print(
                        "GATEWAY_READ_BASELINE: "
                        + json.dumps(
                            {
                                "scope": "disposable synthetic receipt reads; not production or model latency",
                                "transport": "loopback TLS" if tls else "in-process ASGI",
                                "samples": len(latencies),
                                "concurrency_limit": 4,
                                "successes": len(measurements),
                                "p50_ms": round(percentile(50), 3),
                                "p95_ms": round(percentile(95), 3),
                                "max_ms": round(latencies[-1], 3),
                                "requests_per_second": round(len(latencies) / duration, 3),
                            },
                            sort_keys=True,
                        )
                    )

                    # A separate cohort exercises stepped load without changing
                    # the real per-client quota (16/hour) or earlier checks.
                    # Each of 12 identities consumes 12 admissions across three phases.
                    import resource

                    for concurrency in (1, 4, 12):
                        load_gate = asyncio.Semaphore(concurrency)

                        async def load_read(index, gate):
                            identity = 4 + index % 12
                            async with gate:
                                start = time.perf_counter()
                                response = await (one if index % 2 else two).get(
                                    read_path, headers=headers(identity)
                                )
                                elapsed = (time.perf_counter() - start) * 1000
                            self.assertEqual(response.status_code, 200, response.text)
                            expected = original if identity % 2 == 0 else separate.json()["record"]
                            self.assertEqual(response.json()["record"], expected)
                            return elapsed, response.headers.get("X-Fixture-Instance")

                        cpu_start = time.process_time()
                        started = time.perf_counter()
                        samples = await asyncio.gather(*(load_read(i, load_gate) for i in range(48)))
                        elapsed = time.perf_counter() - started
                        cpu_ms = (time.process_time() - cpu_start) * 1000
                        timings = sorted(value for value, _ in samples)
                        self.assertGreater(elapsed, 0)
                        self.assertTrue(all(value >= 0 for value in timings))
                        if tls:
                            self.assertEqual({instance for _, instance in samples}, {"18081", "18082"})
                        print(
                            "GATEWAY_READ_STEPPED_LOAD: "
                            + json.dumps(
                                {
                                    "scope": "disposable synthetic receipt reads; no production capacity claim",
                                    "transport": "loopback TLS" if tls else "in-process ASGI",
                                    "concurrency_limit": concurrency,
                                    "samples": len(samples),
                                    "successes": len(samples),
                                    "p50_ms": round(timings[(len(timings) * 50 + 99) // 100 - 1], 3),
                                    "p95_ms": round(timings[(len(timings) * 95 + 99) // 100 - 1], 3),
                                    "max_ms": round(timings[-1], 3),
                                    "requests_per_second": round(len(samples) / elapsed, 3),
                                    "fixture_process_cpu_ms": round(cpu_ms, 3),
                                    "fixture_process_peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                                },
                                sort_keys=True,
                            )
                        )

                    # Instrument the existing functions only in the disposable
                    # fixture. No caching, shortcuts, or payload/identity logging.
                    # The fourth phase uses the remaining four admissions per
                    # synthetic identity under the unchanged hourly cap.
                    stage_targets = (
                        ("auth_file_read", integration_auth, "_read_client_file"),
                        ("auth_parse_validate", integration_auth, "_configured_clients"),
                        ("tenant_store_resolution", gateway_qualification, "record_store"),
                        ("postgres_quota_admission", integration_quota, "_admit"),
                        ("receipt_read_inclusive", gateway_qualification, "read_calculation"),
                        ("receipt_validation_nested", gateway_receipts, "_validate"),
                    )
                    stage_samples = {name: [] for name, _, _ in stage_targets}
                    sample_lock = threading.Lock()

                    def measure(name, operation):
                        def timed(*args, **kwargs):
                            started = time.perf_counter_ns()
                            try:
                                return operation(*args, **kwargs)
                            finally:
                                elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000
                                with sample_lock:
                                    stage_samples[name].append(elapsed_ms)

                        return timed

                    with ExitStack() as stack:
                        for name, module, attribute in stage_targets:
                            original_operation = getattr(module, attribute)
                            stack.enter_context(patch.object(module, attribute, measure(name, original_operation)))
                        profile_gate = asyncio.Semaphore(4)
                        profiled = await asyncio.gather(*(load_read(i, profile_gate) for i in range(48)))
                    self.assertEqual(len(profiled), 48)
                    if tls:
                        self.assertEqual({instance for _, instance in profiled}, {"18081", "18082"})
                    for name, values in stage_samples.items():
                        self.assertEqual(len(values), 48, name)
                        self.assertTrue(all(value >= 0 for value in values))
                        values.sort()
                        print(
                            "GATEWAY_READ_STAGE: "
                            + json.dumps(
                                {
                                    "scope": "instrumented disposable fixture; overlapping stage times",
                                    "stage": name,
                                    "samples": len(values),
                                    "p50_ms": round(values[23], 3),
                                    "p95_ms": round(values[45], 3),
                                    "max_ms": round(values[-1], 3),
                                },
                                sort_keys=True,
                            )
                        )

        with admin() as connection:
            counts = dict(
                connection.execute(
                    "SELECT tenant_id, count(*) FROM orqevia_gateway_budget.reservation GROUP BY tenant_id"
                ).fetchall()
            )
            self.assertEqual(counts, {tenants[0]: 3, tenants[1]: 1})
            quota_count = connection.execute("SELECT sum(admitted) FROM orqevia_integration_quota.counter").fetchone()[
                0
            ]
            self.assertEqual(quota_count, 232)
            admissions = dict(
                connection.execute(
                    "SELECT client_id, sum(admitted) FROM orqevia_integration_quota.counter GROUP BY client_id"
                ).fetchall()
            )
            for identity in identities[4:]:
                self.assertEqual(admissions[identity], 16)
        print("GATEWAY_NETWORK: TLS, scoped identity, shared tenant budget, quota, evidence and isolation PASS")
