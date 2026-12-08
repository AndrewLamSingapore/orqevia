"""In-process ASGI HTTP quota contract proof; never an externally served API."""

import asyncio
import hmac
import json
import secrets
import uuid
from datetime import timedelta

import httpx
import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from labs.csd.infrastructure.quota.qualify import ADMIT, connect


def owner_admit(conn, identity):
    now, window = conn.execute(
        "SELECT statement_timestamp(), date_trunc('hour', statement_timestamp(), 'UTC')"
    ).fetchone()
    row = conn.execute(ADMIT, (identity, window)).fetchone()
    return row is not None, 0 if row is not None else max(
        1, int((window + timedelta(hours=1) - now).total_seconds()) + 1
    )


def build_fixture(identities, connector=connect, admit=owner_admit):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.post("/synthetic-admission")
    def admission(request: Request):
        authorization = request.headers.get("authorization", "")
        if not authorization.startswith("Bearer "):
            return JSONResponse({"code": "AUTH_REQUIRED"}, status_code=401)
        token = authorization[7:].encode("utf-8")
        identity = next(
            (tenant for key, tenant in identities.items() if hmac.compare_digest(key, token)), None
        )
        if identity is None:
            return JSONResponse({"code": "AUTH_REQUIRED"}, status_code=401)
        try:
            with connector() as conn:
                allowed, retry = admit(conn, identity)
        except psycopg.Error:
            return JSONResponse({"code": "QUOTA_UNAVAILABLE"}, status_code=503)
        if not allowed:
            return JSONResponse({"code": "QUOTA_EXCEEDED"}, status_code=429, headers={"Retry-After": str(retry)})
        return JSONResponse({"code": "SYNTHETIC_ADMITTED"}, status_code=200)

    return app


async def run(connector=connect, admit=owner_admit, counter_table="csd_quota_counter"):
    if counter_table not in {"csd_quota_counter", "csd_quota_private.counter"}:
        raise ValueError("Unknown fixture counter table")
    tokens = [secrets.token_urlsafe(32), secrets.token_urlsafe(32)]
    identities = {token.encode(): uuid.uuid4() for token in tokens}
    instances = [build_fixture(identities, connector, admit) for _ in range(2)]

    def headers(index):
        return {"Authorization": f"Bearer {tokens[index]}"}

    async with (
        httpx.AsyncClient(transport=httpx.ASGITransport(app=instances[0]), base_url="http://fixture") as one,
        httpx.AsyncClient(transport=httpx.ASGITransport(app=instances[1]), base_url="http://fixture") as two,
    ):
        clients = (one, two)
        for bad in ({}, {"Authorization": "Bearer invalid-fixture"}):
            denied = await one.post("/synthetic-admission", headers=bad)
            if denied.status_code != 401:
                raise RuntimeError("Unauthorized request admitted")
        gate = asyncio.Semaphore(16)

        async def request(index):
            async with gate:
                return await clients[index % 2].post(
                    "/synthetic-admission",
                    headers={**headers(0), "X-Tenant-ID": str(identities[tokens[1].encode()])},
                )

        results = await asyncio.gather(*(request(i) for i in range(100)))
        counts = {code: sum(r.status_code == code for r in results) for code in (200, 429)}
        if counts != {200: 16, 429: 84}:
            raise RuntimeError("HTTP quota contention failed or trusted hour boundary crossed")
        if any(
            not 1 <= int(r.headers["Retry-After"]) <= 3600 for r in results if r.status_code == 429
        ):
            raise RuntimeError("Invalid Retry-After")
        other = await two.post("/synthetic-admission", headers=headers(1))
        if other.status_code != 200:
            raise RuntimeError("Independent identity quota failed")
        with connect() as conn:
            first, second = identities.values()
            for tenant, expected in ((first, 16), (second, 1)):
                rows = conn.execute(
                    f"SELECT admitted FROM {counter_table} WHERE tenant_id = %s", (tenant,)
                ).fetchall()
                if rows != [(expected,)]:
                    raise RuntimeError("Unexpected persisted identity counters")

    def unavailable():
        raise psycopg.OperationalError("synthetic failure must not enter HTTP response")

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=build_fixture(identities, unavailable, admit)), base_url="http://fixture"
    ) as failed:
        response = await failed.post("/synthetic-admission", headers=headers(0))
        if response.status_code != 503 or response.json() != {"code": "QUOTA_UNAVAILABLE"}:
            raise RuntimeError("Quota outage did not fail closed")

    print(
        json.dumps(
            {
                "status": "PASS",
                "scope": "IN_PROCESS_ASGI_DISPOSABLE_POSTGRES_ONLY",
                "restricted_runtime": counter_table == "csd_quota_private.counter",
                "instances": 2,
                "attempts": 100,
                "http_200": counts[200],
                "http_429": counts[429],
                "unauthorized_http_401": "PASS",
                "retry_after": "PASS",
                "tenant_header_spoof": "DENIED",
                "independent_identity": "PASS",
                "database_outage_http_503": "PASS",
                "production_ingress_enabled": False,
                "external_requests": 0,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    asyncio.run(run())
