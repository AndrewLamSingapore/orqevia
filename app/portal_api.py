from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .integration_auth import IntegrationPrincipal
from .integration_quota import require_portal_admission
from .integration_records import TenantStore, connect_records, record_store
from .portal_integration import (
    build_experiment_spec,
    validate_experiment_candidate,
    validate_experiment_spec,
)


class CandidateEnvelope(BaseModel):
    candidate: dict


router = APIRouter(
    prefix="/api/integrations/portal",
    tags=["portal-integration"],
    dependencies=[Depends(require_portal_admission)],
)


def ensure_portal_schema(store: TenantStore | None = None) -> None:
    connection = connect_records(store)
    try:
        connection.execute("""CREATE TABLE IF NOT EXISTS portal_experiments(
            candidate_id TEXT PRIMARY KEY,
            experiment_id TEXT NOT NULL UNIQUE,
            candidate_json TEXT NOT NULL,
            spec_json TEXT NOT NULL,
            specialist TEXT,
            approval_state TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""")
        connection.commit()
    finally:
        connection.close()


@router.post("/experiments")
def ingest_portal_experiment(
    envelope: CandidateEnvelope, principal: IntegrationPrincipal = Depends(require_portal_admission)
):
    store = record_store(principal)
    try:
        candidate = validate_experiment_candidate(envelope.candidate)
        if candidate["status"] not in {"proposed", "accepted"}:
            raise ValueError("only proposed or accepted candidates may be ingested")
        spec = validate_experiment_spec(build_experiment_spec(candidate))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    ensure_portal_schema(store)
    connection = connect_records(store)
    try:
        existing = connection.execute(
            "SELECT spec_json FROM portal_experiments WHERE candidate_id=?",
            (candidate["candidate_id"],),
        ).fetchone()
        if existing:
            return {
                "candidate": candidate,
                "experiment_spec": json.loads(existing["spec_json"]),
                "idempotent": True,
            }
        verification = spec.get("verification") or {}
        connection.execute(
            """INSERT INTO portal_experiments(
                   candidate_id,experiment_id,candidate_json,spec_json,specialist,
                   approval_state,created_at,updated_at
               ) VALUES(?,?,?,?,?,?,?,?)""",
            (
                candidate["candidate_id"],
                spec["experiment_id"],
                json.dumps(candidate, ensure_ascii=False),
                json.dumps(spec, ensure_ascii=False),
                verification.get("specialist"),
                spec["approval_state"],
                spec["created_at"],
                spec["created_at"],
            ),
        )
        connection.commit()
    finally:
        connection.close()
    return {"candidate": candidate, "experiment_spec": spec, "idempotent": False}


@router.get("/experiments")
def list_portal_experiments(principal: IntegrationPrincipal = Depends(require_portal_admission)):
    """Return persisted specs within the authenticated record boundary."""
    store = record_store(principal)

    ensure_portal_schema(store)
    connection = connect_records(store)
    try:
        rows = connection.execute(
            """SELECT spec_json FROM portal_experiments
               ORDER BY created_at ASC,candidate_id ASC"""
        ).fetchall()
    finally:
        connection.close()
    return {"experiments": [json.loads(row["spec_json"]) for row in rows]}


@router.get("/experiments/{candidate_id}")
def get_portal_experiment(candidate_id: str, principal: IntegrationPrincipal = Depends(require_portal_admission)):
    store = record_store(principal)
    ensure_portal_schema(store)
    connection = connect_records(store)
    try:
        row = connection.execute(
            """SELECT candidate_json,spec_json FROM portal_experiments
               WHERE candidate_id=?""",
            (candidate_id,),
        ).fetchone()
    finally:
        connection.close()
    if not row:
        raise HTTPException(
            status_code=404,
            detail="experiment candidate not found",
        )
    return {
        "candidate": json.loads(row["candidate_json"]),
        "experiment_spec": json.loads(row["spec_json"]),
    }
