"""Nonbillable, durable reservation qualification; no dispatch authority."""

import os
from uuid import UUID

from fastapi import HTTPException

from app.integration_records import TenantStore


def reserve_budget(store: TenantStore, request_id: UUID, binding: str) -> str:
    password = os.environ.get("ORQEVIA_GATEWAY_BUDGET_PASSWORD", "")
    if os.environ.get("ORQEVIA_GATEWAY_BUDGET_MODE") != "local-staging" or not password:
        raise HTTPException(503, "gateway budget unavailable")
    try:
        import psycopg
    except ImportError:
        raise HTTPException(503, "gateway budget unavailable") from None
    try:
        with psycopg.connect(
            host="127.0.0.1",
            port=55432,
            dbname="orqevia_integration_quota",
            user="oq_gateway_budget_runtime",
            password=password,
            connect_timeout=3,
            sslmode="disable",
            options="-c statement_timeout=3000 -c lock_timeout=2000",
        ) as connection:
            row = connection.execute(
                "SELECT orqevia_gateway_budget.reserve(%s, %s, %s)", (store.tenant_id, request_id, binding)
            ).fetchone()
            if row is None or row[0] not in {"RESERVED", "REPLAY", "CONFLICT", "EXHAUSTED"}:
                raise HTTPException(503, "gateway budget unavailable")
            result = row[0]
    except (psycopg.Error, ValueError, OSError):
        raise HTTPException(503, "gateway budget unavailable") from None
    if result == "CONFLICT":
        raise HTTPException(409, "reservation identifier already bound")
    if result == "EXHAUSTED":
        raise HTTPException(429, "qualification budget exhausted")
    return result
