"""Shared backend authentication for the existing integration-token boundary."""

import hmac
import os

from fastapi import Header, HTTPException


def require_integration_token(
    authorization: list[str] | None = Header(default=None),
) -> None:
    expected = os.environ.get("ORQEVIA_INTEGRATION_TOKEN", "")
    if not expected or not expected.isascii():
        raise HTTPException(
            status_code=503,
            detail="ORQEVIA integration authentication is not configured",
        )
    if authorization is None or len(authorization) != 1:
        raise HTTPException(status_code=401, detail="invalid integration token")
    scheme, _, supplied = authorization[0].partition(" ")
    if (
        scheme.lower() != "bearer"
        or not supplied
        or not supplied.isascii()
        or not hmac.compare_digest(supplied, expected)
    ):
        raise HTTPException(status_code=401, detail="invalid integration token")

