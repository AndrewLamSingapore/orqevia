"""Owner-scoped PWA bridge for durable project workflows and agent notebooks."""

from __future__ import annotations

import asyncio
import hashlib
import os
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from . import pwa_sessions
from . import open_access
from .agent_notebook_api import _admin_key as notebook_admin_key

router = APIRouter()


def _owner(request: Request, *, mutation: bool, notebook: bool = False) -> dict:
    cookie_session = any(name in request.cookies for name in (pwa_sessions.ORQEVIA_COOKIE, pwa_sessions.COOKIE))
    if not notebook and open_access.enabled() and not cookie_session:
        return {"clientId":open_access.OPEN_OWNER_ID}
    if not cookie_session:
        raise HTTPException(401, "Trusted Owner session required")
    if any(key in request.headers for key in ("authorization", "x-client-id", "x-orqevia-client-id")):
        raise HTTPException(400, "Ambiguous client identity")
    if not pwa_sessions.origin_valid(request, mutation):
        raise HTTPException(403, "Same-origin access required")
    current = pwa_sessions.require_session(request)
    if current.get("role") != "OWNER":
        raise HTTPException(403, "Owner authority required")
    return current


def _admin_key() -> str:
    key = notebook_admin_key()
    if not key:
        raise HTTPException(503, "Notebook administration is not configured")
    return key


def _backend() -> str:
    base = os.getenv("ORQEVIA_BACKEND_BASE_URL", "http://backend:8000").rstrip("/")
    parsed = urlsplit(base)
    if parsed.scheme != "http" or parsed.netloc != "backend:8000" or parsed.path or parsed.query or parsed.fragment:
        raise HTTPException(503, "Backend service target unavailable")
    return base


async def _forward(request: Request, path: str, *, mutation: bool, notebook: bool = False) -> Response:
    current = _owner(request, mutation=mutation, notebook=notebook)
    token = os.getenv("ORQEVIA_SPINE_TOKEN", "").strip()
    if len(token) < 16:
        raise HTTPException(503, "Backend authority unavailable")
    headers = {
        "Authorization": "Bearer " + token,
        "Accept": request.headers.get("accept", "application/json"),
    }
    if path.startswith("/api/project-workflows"):
        account = current.get("ownerAccountId")
        # Derived only from the authenticated cookie session, never caller headers.
        headers["X-ORQEVIA-Workflow-Owner"] = ("owner-account:" + hashlib.sha256(account.encode()).hexdigest()
            if isinstance(account,str) and account else "unbound")
    if notebook:
        headers["X-ORQEVIA-Actor"] = "owner"
        headers["X-ORQEVIA-Role"] = "OWNER"
        headers["X-ORQEVIA-Notebook-Admin"] = _admin_key()
    body = b""
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        # Only private registered workflow submission needs a larger bounded
        # request. The backend validates the template and 512 KiB encoded input.
        configured_account = os.getenv("ORQEVIA_PWA_OWNER_ACCOUNT_ID","").strip()
        private_batch_body = (path=="/api/project-workflows" and request.method=="POST"
                              and not open_access.enabled() and configured_account
                              and current.get("ownerAccountId")==configured_account)
        body = await asyncio.wait_for(pwa_sessions.bounded_body(request, 768 * 1024 if private_batch_body else 64 * 1024), 3)
        headers["Content-Type"] = request.headers.get("content-type", "application/json")
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(30, connect=3),
            follow_redirects=False,
            trust_env=False,
        ) as client:
            upstream = await client.request(
                request.method,
                _backend() + path,
                params=request.query_params,
                content=body,
                headers=headers,
            )
    except (httpx.HTTPError, TimeoutError, ValueError):
        raise HTTPException(503, "Backend service unavailable") from None
    if len(upstream.content) > 4_000_000:
        raise HTTPException(502, "Backend response exceeds bound")
    return Response(
        upstream.content,
        status_code=upstream.status_code,
        media_type=upstream.headers.get("content-type", "application/json"),
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
            "Content-Disposition": upstream.headers.get("content-disposition", "inline"),
        },
    )


@router.get("/pwa/api/project-workflows{path:path}")
@router.post("/pwa/api/project-workflows{path:path}")
async def project_workflows(request: Request, path: str):
    if path and (not path.startswith("/") or ".." in path or "\\" in path or ":" in path):
        raise HTTPException(404, "Unavailable route")
    mutation = request.method != "GET"
    return await _forward(request, "/api/project-workflows" + path, mutation=mutation)


@router.get("/pwa/api/academy{path:path}")
@router.post("/pwa/api/academy{path:path}")
async def academy(request: Request, path: str):
    if not path.startswith('/') or any(part in path for part in ('..','\\',':','%')):
        raise HTTPException(404,'Unavailable route')
    return await _forward(request, '/api/academy'+path, mutation=request.method != 'GET')


@router.get("/pwa/api/notebooks{path:path}")
@router.post("/pwa/api/notebooks{path:path}")
@router.put("/pwa/api/notebooks{path:path}")
@router.patch("/pwa/api/notebooks{path:path}")
@router.delete("/pwa/api/notebooks{path:path}")
async def notebooks(request: Request, path: str):
    if path and (not path.startswith("/") or ".." in path or "\\" in path):
        raise HTTPException(404, "Unavailable route")
    mutation = request.method != "GET"
    return await _forward(
        request,
        "/api/agent-notebooks" + path,
        mutation=mutation,
        notebook=True,
    )
