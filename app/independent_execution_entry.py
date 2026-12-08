"""Independent, loopback-qualified execution surface; never mount in the owner runtime."""

from __future__ import annotations

import os

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .integration_auth import IntegrationPrincipal, require_integration_token
from .integration_quota import enforce_quota
from .integration_records import record_store


class SyntheticTask(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    quantity: int = Field(ge=1, le=100000)
    units_per_batch: int = Field(ge=1, le=100000)


def require_execution_client(
    authorization: list[str] | None = Header(default=None),
) -> IntegrationPrincipal:
    if (
        os.environ.get("ORQEVIA_INDEPENDENT_EXECUTION_MODE") != "synthetic-staging"
        or os.environ.get("ORQEVIA_INTEGRATION_AUTH_MODE") not in {"scoped", "scoped-file"}
        or os.environ.get("ORQEVIA_INTEGRATION_RECORD_MODE") != "tenant-staging"
        or os.environ.get("ORQEVIA_INTEGRATION_QUOTA_MODE") != "local-staging"
        or os.environ.get("ORQEVIA_LOCAL_ONLY") != "1"
        or os.environ.get("ORQEVIA_CHINA_CLOUD", "0") != "0"
    ):
        raise HTTPException(503, "independent execution is not enabled")
    principal = require_integration_token(authorization)
    if principal.client_id is None or "synthetic.execute" not in principal.scopes:
        raise HTTPException(403, "execution scope denied")
    if record_store(principal) is None:
        raise HTTPException(503, "execution tenant unavailable")
    return enforce_quota(principal)


app = FastAPI(
    title="ORQEVIA independent synthetic execution qualification",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


@app.post("/v1/synthetic/batch-capacity")
def execute_synthetic_task(task: SyntheticTask, principal: IntegrationPrincipal = Depends(require_execution_client)):
    # The existing SDK demonstration runs in a fresh temporary ledger.
    # There is intentionally no owner queue import, model, secret or outbound call.
    from scripts.public_execution_lab import execute

    try:
        evidence = execute(str(task.quantity), str(task.units_per_batch))
        if (
            evidence["receipt_check"]["verdict"] != "VALID"
            or evidence["ledger_check"]["verdict"] != "VALID"
            or evidence["tampered_receipt_check"]["verdict"] != "INVALID"
        ):
            raise ValueError("integrity check")
    except Exception:
        raise HTTPException(503, "synthetic execution unavailable") from None
    return {
        "mode": "SYNTHETIC_LOCAL",
        "result": evidence["result"],
        "receipt": evidence["receipt"],
        "receipt_integrity": evidence["receipt_check"]["verdict"],
        "ledger_integrity": evidence["ledger_check"]["verdict"],
        "verification": "PARTIAL",
        "signature": None,
        "provider_calls": 0,
    }
