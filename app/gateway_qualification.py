"""Private independent gateway qualification, never an owner-runtime entrypoint."""

import asyncio
import os
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app import open_access
from app.gateway_receipts import read_calculation, record_calculation
from app.integration_auth import IntegrationPrincipal, require_integration_token
from app.integration_quota import enforce_quota
from app.integration_records import TenantStore, record_store
from app.observability import PRIVACY_FASTAPI_TELEMETRY
from scripts.public_execution_lab import execute


app = FastAPI(
    title="ORQEVIA independent gateway qualification",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    telemetry=PRIVACY_FASTAPI_TELEMETRY,
)
_MAX_BODY_BYTES = 8192
_BODY_TIMEOUT_SECONDS = 5


@app.middleware("http")
async def bound_qualification_body(request: Request, call_next):
    # Bound actual bytes, including bodies without Content-Length. No
    # parsing, admission, storage or model selection on oversized requests.
    if request.method == "POST":
        body = bytearray()
        try:
            async with asyncio.timeout(_BODY_TIMEOUT_SECONDS):
                async for chunk in request.stream():
                    if len(body) + len(chunk) > _MAX_BODY_BYTES:
                        return JSONResponse(status_code=413, content={"detail": "gateway request too large"})
                    body.extend(chunk)
        except TimeoutError:
            return JSONResponse(status_code=408, content={"detail": "gateway request timeout"})
        request._body = bytes(body)
    return await call_next(request)


@app.exception_handler(RequestValidationError)
async def invalid_request(_request: Request, _error: RequestValidationError):
    return JSONResponse(status_code=422, content={"detail": "invalid gateway request"})


def require_gateway_client(
    principal: IntegrationPrincipal = Depends(require_integration_token),
) -> TenantStore:
    if (
        open_access.enabled()
        or os.environ.get("ORQEVIA_GATEWAY_MODE") != "qualification"
        or os.environ.get("ORQEVIA_INTEGRATION_AUTH_MODE") != "scoped-file"
        or os.environ.get("ORQEVIA_INTEGRATION_QUOTA_MODE") != "local-staging"
        or os.environ.get("ORQEVIA_INTEGRATION_RECORD_MODE") != "tenant-staging"
    ):
        raise HTTPException(503, "gateway qualification unavailable")
    if principal.client_id is None or "gateway" not in principal.scopes:
        raise HTTPException(403, "gateway access denied")
    store = record_store(principal)
    if store is None:
        raise HTTPException(503, "gateway qualification unavailable")
    enforce_quota(principal)
    return store


class Calculation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    quantity: Annotated[int, Field(ge=1, le=100000)]
    units_per_batch: Annotated[int, Field(ge=1, le=100000)]


class ProviderPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    provider_id: Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_-]+$")]
    allow_cloud: Literal[True]
    data_classification: Literal["CLOUD_PERMITTED"]


@app.post("/v1/qualification/calculate")
def calculate(body: Calculation, _store: TenantStore = Depends(require_gateway_client)):
    # Existing SDK creates a fresh temporary ledger, never the owner's ledger.
    return execute(str(body.quantity), str(body.units_per_batch))


class ProviderReservation(ProviderPlan):
    request_id: Annotated[str, Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")]


def build_provider_plan(body: ProviderPlan):
    raise HTTPException(410, "external provider execution retired")


@app.post("/v1/qualification/provider-plan")
def provider_plan(body: ProviderPlan, _store: TenantStore = Depends(require_gateway_client)):
    return build_provider_plan(body)[0]


@app.post("/v1/qualification/provider-reserve")
def provider_reserve(body: ProviderReservation, store: TenantStore = Depends(require_gateway_client)):
    raise HTTPException(410, "external provider execution retired")


class RecordedCalculation(Calculation):
    request_id: Annotated[str, Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")]


@app.post("/v1/qualification/calculations")
def calculate_recorded(body: RecordedCalculation, store: TenantStore = Depends(require_gateway_client)):
    request_id = UUID(body.request_id)
    if request_id.int == 0:
        raise HTTPException(422, "invalid execution identifier")
    record, replay = record_calculation(store, request_id, body.quantity, body.units_per_batch)
    return {"record": record, "replay": replay}


@app.get("/v1/qualification/calculations/{request_id}")
def retrieve_calculation(request_id: UUID, store: TenantStore = Depends(require_gateway_client)):
    return {"record": read_calculation(store, request_id)}
