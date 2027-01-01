"""Dell wire contract over the existing task/ownership store; no new executor.

TLS must terminate at an explicitly configured trusted server. This module never
trusts a caller-supplied Forwarded header to turn HTTP into HTTPS.
"""
import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse, JSONResponse
from pydantic import ValidationError, BaseModel, ConfigDict, Field

from . import interface_node as node
from .artifact_factory import ArtifactFactory
from . import open_access

router = APIRouter(prefix='/interface/v1', tags=['dell-contract'])

PUBLIC_FABRICS_SUMMARY = [
    ("f01", "Ollama Local", "IMPLEMENTED"), ("f02", "Knowledge MiniLM", "IMPLEMENTED"),
    ("f03", "Semantic NLI", "IMPLEMENTED"), ("f04", "Geospatial Intelligence", "IMPLEMENTED"),
    ("f05", "Portfolio Event Fabric", "VERIFIED"), ("f06", "MLP Fabric", "VERIFIED"),
    ("f07", "HF Gemma Nano", "VERIFIED"), ("f08", "Agent Orchestration", "IMPLEMENTED"),
    ("f09", "Tool & MCP", "IMPLEMENTED"), ("f10", "Code Intelligence", "IMPLEMENTED"),
    ("f11", "Browser Intelligence", "IMPLEMENTED"), ("f12", "Verification & Evaluation", "IMPLEMENTED"),
    ("f13", "Security Intelligence", "IMPLEMENTED"), ("f14", "Memory & Context", "IMPLEMENTED"),
    ("f15", "Observability", "IMPLEMENTED"), ("f16", "Deployment & DevOps", "IMPLEMENTED"),
    ("f17", "Multimodal Intelligence", "IMPLEMENTED"), ("f18", "Creative Media", "IMPLEMENTED"),
    ("f19", "Research Intelligence", "IMPLEMENTED"), ("f20", "Knowledge Graph", "IMPLEMENTED"),
    ("f21", "Simulation & Digital Twin", "PROPOSED"), ("f22", "Decision Intelligence", "PROPOSED"),
    ("f23", "Workflow Automation", "IMPLEMENTED"), ("f24", "Human Governance", "IMPLEMENTED"),
    ("f25", "Causal Reasoning", "PROPOSED"), ("f26", "Forecasting", "PROPOSED"),
    ("f27", "Optimization", "PROPOSED"), ("f28", "Privacy & Confidential Computing", "PROPOSED"),
    ("f29", "Identity & Trust", "IMPLEMENTED"), ("f30", "Document Intelligence", "IMPLEMENTED"),
    ("f31", "Voice & Speech", "PROPOSED"), ("f32", "Computer Vision", "IMPLEMENTED"),
    ("f33", "Robotics & Edge", "PROPOSED"), ("f34", "Financial Intelligence", "PROPOSED"),
    ("f35", "Scientific Computing", "PROPOSED"), ("f36", "Adversarial Testing", "IMPLEMENTED"),
]

@router.get('/registry', include_in_schema=False)
def public_registry_summary():
    return {
        'protocol': 'orqevia.interface.v1',
        'registry': {
            'fabrics': [{'id': f, 'name': n, 'status': s} for f, n, s in PUBLIC_FABRICS_SUMMARY],
            'total': len(PUBLIC_FABRICS_SUMMARY),
        },
        'note': 'Public-safe catalog summary. Operation execution requires a bound-owner session.',
    }


def authorize(request: Request, capability: str):
    if request.url.scheme != 'https' and not open_access.enabled():
        raise HTTPException(426, 'HTTPS required')
    client = request.headers.get('x-client-id')
    dell_client = request.headers.get('x-orqevia-client-id')
    if client is not None and dell_client is not None and client != dell_client:
        raise HTTPException(400, 'Conflicting client identity headers')
    client = dell_client if dell_client is not None else client
    authorization = request.headers.get('authorization')
    if open_access.enabled() and client is None:
        client = open_access.OPEN_OWNER_ID
    client = node.client_identity(client, authorization, capability)
    try:
        policy = node.client_policy(client)
        expiry = float(policy['expires_at'])
        valid = expiry > time.time() and capability in policy['capabilities']
    except (KeyError, TypeError, ValueError):
        valid = False
    if not valid:
        raise HTTPException(403, 'Client scope expired or unavailable')
    return client, authorization


@router.get('/identity')
def identity(request: Request):
    authorize(request, 'identity.read')
    host_id = os.getenv('ORQEVIA_INTERFACE_HOST_ID', '').strip()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,95}', host_id):
        raise HTTPException(503, 'Host identity is not configured')
    pin = os.getenv('ORQEVIA_INTERFACE_SPKI_SHA256', '')
    if not re.fullmatch(r'[0-9a-fA-F]{64}', pin):
        raise HTTPException(503, 'Host certificate pin is not configured')
    version = os.getenv('ORQEVIA_INTERFACE_RUNTIME_VERSION', 'UNKNOWN')
    if not re.fullmatch(r'[A-Za-z0-9._+-]{1,96}', version):
        version = 'UNKNOWN'
    candidate_status = os.getenv('ORQEVIA_INTERFACE_CANDIDATE_STATUS', 'UNKNOWN')
    if candidate_status not in {'UNKNOWN', 'ISOLATED_CANDIDATE', 'QUALIFICATION_RUNTIME', 'PRODUCTION'}:
        candidate_status = 'UNKNOWN'
    revision = os.getenv('ORQEVIA_INTERFACE_RUNTIME_REVISION', 'UNKNOWN').strip().lower()
    if revision != 'UNKNOWN' and not re.fullmatch(r'[0-9a-f]{40}', revision):
        revision = 'UNKNOWN'
    result = {'contract': 'orqevia.interface.v1', 'host_id': host_id,
            'role': 'AUTHORITATIVE_ORQEVIA_HOST', 'client_role': 'THIN_CLIENT',
            'runtime_version': version, 'runtime_revision': revision,
            'candidate_status': candidate_status,
            'tls_spki_sha256': pin.lower(), 'transport': 'HTTPS',
            'pin_verification': 'Client must independently verify the TLS peer against its adopted pin'}
    if request.headers.get('x-orqevia-client-id') is not None:
        public_key = os.getenv('ORQEVIA_INTERFACE_PUBLIC_KEY', '')
        if not public_key or len(public_key) > 8192 or 'PRIVATE KEY' in public_key:
            raise HTTPException(503, 'Public identity key is not configured')
        canonical = {'hostname': result['host_id'], 'role': 'AUTHORITATIVE_ORQEVIA',
                     'protocolVersion': '1', 'publicKey': public_key}
        result.update(canonical)
        result['identity_sha256'] = hashlib.sha256(json.dumps(canonical, ensure_ascii=False,
            separators=(',', ':')).encode('utf-8')).hexdigest().upper()
    return result


@router.get('/health')
def health(request: Request):
    client, auth = authorize(request, 'health.read')
    return node.health(client, auth)


@router.get('/telemetry')
def telemetry(request: Request):
    client, _ = authorize(request, 'health.read')
    from .interface_telemetry import snapshot
    from .workspace_observation import owned_work_snapshot
    policy = node.client_policy(client)
    return JSONResponse(snapshot(client, policy.get('role', 'UNKNOWN'),
                                 work_observation=owned_work_snapshot(client, policy)),
                        headers={'Cache-Control': 'private, no-store'})


def task_wire(value, request, task_id=None):
    if request.headers.get('x-orqevia-client-id') is None:
        return value
    result = dict(value)
    result['taskId'] = value.get('task_id', value.get('id', task_id or ''))
    # Preserve exact internal state separately; do not turn partial failure into success.
    result['internal_state'] = value.get('state')
    result['state'] = {'COMPLETED_WITH_FAILURES': 'FAILED', 'CANCELLED': 'FAILED',
        'CANCELLATION_REQUESTED': 'WAITING', 'INTERRUPTED': 'RECOVERING',
        'reconciliation_required': 'RECOVERING', 'WAITING FOR RESOURCE': 'WAITING',
        'QUEUED': 'WAITING'}.get(value.get('state'), value.get('state'))
    result['message'] = value.get('message', result['internal_state'] or '')
    result['updatedAt'] = value.get('updatedAt', value.get('updated_at', ''))
    metadata=value.get('execution_metadata')
    if metadata is not None:
        if metadata.get('task_id')!=result['taskId']:
            raise HTTPException(500,'Authoritative task metadata binding mismatch')
        result['executionMetadata']=metadata
    return result


@router.post('/objectives', status_code=202)
def submit(body: dict, request: Request):
    client, auth = authorize(request, 'objective.submit')
    body = dict(body)
    key = request.headers.get('idempotency-key')
    if key is not None:
        if 'idempotency_key' in body and body['idempotency_key'] != key:
            raise HTTPException(400, 'Conflicting idempotency keys')
        body['idempotency_key'] = key
    try:
        objective = node.Objective.model_validate(body)
    except ValidationError:
        raise HTTPException(422, 'Invalid objective payload')
    return task_wire(node.submit(objective, client, auth), request)


def submit_sha256_mission(message: dict, request: Request):
    """Internal allowlisted mission adapter; deliberately not a mounted route.

    The trusted transport must supply the actual HTTPS request and a
    server-bound scoped client credential. Tool arguments convey only content
    and a caller-stable key. OAuth subject mapping and TLS termination are
    transport responsibilities, not provided by this adapter.
    """
    from .interface_client_checks import scope_is_current

    if open_access.enabled():
        raise HTTPException(403, 'Guarded mission mode required')
    principal, _ = authorize(request, 'mcp.mission.sha256')
    policy = node.client_policy(principal)
    if (not scope_is_current(policy, 'mcp.mission.sha256')
            or not scope_is_current(policy, 'objective.submit')
            or policy.get('data_classification') != 'LOCAL_ONLY'
            or policy.get('max_cost_usd') != 0
            or policy.get('role') == 'OWNER'):
        raise HTTPException(403, 'Restricted mission policy required')
    if not isinstance(message, dict) or set(message) != {'content', 'idempotency_key'}:
        raise HTTPException(422, 'Invalid mission arguments')
    content, key = message['content'], message['idempotency_key']
    try:
        valid = (isinstance(content, str) and 0 < len(content.encode('utf-8')) <= 4096
                 and isinstance(key, str) and re.fullmatch(r'[A-Za-z0-9._:-]{1,100}', key))
    except UnicodeError:
        valid = False
    if not valid:
        raise HTTPException(422, 'Invalid mission arguments')
    return submit({'objective': 'sha256', 'context': content,
                   'deterministic_operation': 'sha256', 'idempotency_key': key}, request)




class Continuation(BaseModel):
    model_config=ConfigDict(extra='forbid')
    objective: str=Field(min_length=1,max_length=20000)
    context: str=Field(default='',max_length=76000)
    expected_revision: int=Field(ge=0,strict=True)
    idempotency_key: str=Field(min_length=1,max_length=100)
    deterministic_operation: Literal['sha256','json_format','json_validate','weighted_decision'] | None = None


@router.post('/tasks/{task_id}/continue',status_code=202)
def continue_task(task_id: str,body: dict,request: Request):
    client,auth=authorize(request,'objective.submit')
    node.own_task(task_id,client)
    body=dict(body)
    key=request.headers.get('idempotency-key')
    if key is not None:
        if 'idempotency_key' in body and body['idempotency_key']!=key:raise HTTPException(400,'Conflicting idempotency keys')
        body['idempotency_key']=key
    try:turn=Continuation.model_validate(body)
    except ValidationError:raise HTTPException(422,'Invalid continuation payload')
    policy=node.client_policy(client)
    objective=node.objective_api.ObjectiveRequest(objective=turn.objective,context=turn.context,
        data_classification=policy.get('data_classification','LOCAL_ONLY'),max_cost_usd=policy.get('max_cost_usd',0),
        priority=node.dispatch_priority(policy),deterministic_operation=turn.deterministic_operation)
    return node.objective_api.continue_objective(task_id,objective,turn.expected_revision,turn.idempotency_key,node.owner_transport())


@router.get('/tasks/{task_id}')
def task(task_id: str, request: Request):
    client, auth = authorize(request, 'task.read')
    return task_wire(node.task_status(task_id, client, auth), request, task_id)


@router.post('/tasks/{task_id}/cancel')
def cancel(task_id: str, request: Request):
    client, auth = authorize(request, 'task.cancel')
    return task_wire(node.cancel(task_id, client, auth), request, task_id)


@router.get('/tasks/{task_id}/events')
def events(task_id: str, request: Request):
    # A bounded reconnectable SSE snapshot, not the process-wide audit ledger.
    # Ownership is checked before headers; the opaque digest permits deduplication
    # without persisting a second event/task database.
    client, auth = authorize(request, 'task.read')
    status = node.task_status(task_id, client, auth)
    payload = {'task_id': task_id, 'state': status['state'], 'revision':status.get('revision',0),
               'jobs': [{'id': step['job'].get('id'), 'status': step['job'].get('status')}
                        for step in status.get('steps', []) if 'job' in step]}
    payload = task_wire(payload, request, task_id)
    raw = json.dumps(payload, sort_keys=True, separators=(',', ':'))
    cursor = hashlib.sha256(raw.encode()).hexdigest()
    event_type = '' if request.headers.get('x-orqevia-client-id') is not None else 'event: task.status\n'
    frame = '' if request.headers.get('last-event-id') == cursor else f'id: {cursor}\n{event_type}data: {raw}\n\n'
    return StreamingResponse(iter([frame]), media_type='text/event-stream',
                             headers={'Cache-Control': 'no-store', 'X-Event-Mode': 'bounded-snapshot'})


@router.get('/tasks/{task_id}/artifacts')
def artifacts(task_id: str, request: Request, offset: int = 0, limit: int = 100):
    client, _ = authorize(request, 'artifact.read')
    node.own_task(task_id, client)
    if not 0 <= offset <= 100000 or not 1 <= limit <= 100:
        raise HTTPException(422, 'Invalid page bounds')
    # The adopted seven-route protocol has no separate materialization POST.
    # Resolve a terminal result to its stable ArtifactFactory snapshot here;
    # unfinished tasks remain readable and produce no placeholder artifact.
    status = node.objective_api.get(task_id, node.owner_transport())
    if status.get('state') in {'COMPLETED', 'COMPLETED_WITH_FAILURES'}:
        latest=node.create_task_artifact(task_id, node.owner_transport())
    else:latest=None
    factory = ArtifactFactory(Path(os.getenv('ORQEVIA_DATA_DIR', '/data')) / 'artifacts')
    items = []
    # Only application-owned, integrity-verified metadata is published. No paths,
    # raw prompts, other-client artifacts or process-wide records are returned.
    # Filter unrelated task metadata before opening or hashing their payloads.
    for folder in sorted(factory.root.iterdir()):
        try:
            metadata, raw = factory.retrieve(folder.name, expected={"task_id": task_id})
        except (ValueError, KeyError, FileNotFoundError, OSError):
            continue
        if metadata.get('task_id') == task_id:
            from .public_task_errors import publishable_task_artifact
            if not publishable_task_artifact(metadata,raw):continue
            items.append({key: metadata[key] for key in ('artifact_id', 'task_id', 'type', 'sha256', 'bytes', 'validation_state')}
                | {'runtime_revision':metadata.get('runtime_revision','UNKNOWN'),'provenance':'ARTIFACT_STORE'})
    if request.headers.get('x-orqevia-client-id') is not None:
        items = [dict(item, artifactId=item['artifact_id'], taskId=item['task_id'],
                      status=item['validation_state']) for item in items]
    artifact_metadata=None if latest is None else {
        'artifact_id':latest['artifact_id'],'sha256':latest['sha256'],'bytes':latest['bytes'],
        'provenance':'ARTIFACT_STORE'}
    return {'task_id': task_id, 'taskId': task_id, 'revision':status.get('revision',0),
            'latest_result_artifact_id':latest.get('artifact_id') if latest else None, 'artifacts': items[offset:offset + limit],
            'authoritative_artifact':artifact_metadata,
            'next_offset': offset + limit if offset + limit < len(items) else None}


@router.get('/artifacts/{artifact_id}')
def artifact(artifact_id: str, request: Request):
    client, auth = authorize(request, 'artifact.read')
    return node.artifact(artifact_id, client, auth)
