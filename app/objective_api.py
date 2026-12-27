"""Bounded logical orchestration over the single shared inference scheduler."""
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import uuid

from fastapi import APIRouter, Header, HTTPException
from pydantic import Field

from .agent_dispatch_api import AgentRequest, dispatch_request
from .agent_registry import RegistryError, agent_record, responsibility_owner
from .capability_selection import select_capability
from . import compute_queue_api
from .client_auth import authenticate_owner
from .ready_work import WorkItem, run_ready_work

router=APIRouter(prefix='/api/agents/objectives',tags=['governed-objectives'])


def utcnow():
    return datetime.now(timezone.utc).isoformat()


_INFERENCE_CODES = frozenset('''AUTHENTICATION CANCELLED CAPACITY CIRCUIT_CLOCK_INVALID
CIRCUIT_INFLIGHT_LIMIT CIRCUIT_PROVIDER_INVALID CIRCUIT_REGISTRY_FULL
CONTEXT_BUDGET_EXCEEDED CREDENTIAL_UNAVAILABLE DATA_LOCALITY
EMPTY_OR_INCOMPLETE_RESPONSE FALLBACK_CONFIGURATION_INVALID FALLBACK_EXHAUSTED
FALLBACK_POLICY_DENIED FALLBACK_UNQUALIFIED HF_BUDGET_NOT_RESERVED
HF_CREDENTIAL_SCOPE_DENIED HF_EXPLICIT_SELECTION_REQUIRED HF_FALLBACK_NOT_PERMITTED
HF_FALLBACK_POLICY_INVALID HF_NON_HF_FALLBACK_NOT_PERMITTED INCOMPLETE_STREAM
INVALID_MESSAGES INVALID_QA_ANSWER_SPAN INVALID_QA_INPUT INVALID_RETRY_LIMIT
INVALID_TIMEOUT INVALID_USAGE MALFORMED_QA_RESPONSE MALFORMED_STREAM
MODEL_PROVIDER_UNPINNED OUTPUT_BUDGET_EXHAUSTED OUTPUT_BUDGET_INVALID
PROVIDER_ADAPTER_FAILURE PROVIDER_CIRCUIT_OPEN PROVIDER_HTTP_FAILURE
PROVIDER_STREAM_FAILURE PROVIDER_TIMEOUT PROVIDER_TRANSPORT_FAILURE
PROVIDER_UNAVAILABLE PROVIDER_UNQUALIFIED QA_INPUT_BUDGET_EXCEEDED
QA_RESPONSE_SIZE_EXCEEDED RATE_LIMIT REASONING_BUDGET_CONFIG_INVALID
REASONING_BUDGET_COST_EXCEEDED REASONING_BUDGET_EXTENSION_DENIED
REASONING_BUDGET_PRICE_UNAVAILABLE STREAM_SIZE_EXCEEDED TASK_TIMEOUT
LOCAL_INFERENCE_FAILED STRICT_JSON_CONTRACT_FAILED UNSUPPORTED_COMPLETION
INVALID_PROVIDER_TRACE PROVIDER_TRACE_CHANGED EXTERNAL_PROVIDER_EXECUTION_RETIRED'''.split())
_INFERENCE_DETAILS = frozenset(('agent_id', 'provider', 'model', 'cached_tokens',
    'retries', 'success', 'failure_kind', 'requested_tier', 'requested_provider',
    'requested_model', 'fallback_route', 'error_classifications'))
_INFERENCE_ATTRIBUTION = frozenset(('input_tokens','output_tokens',
    'provider_request_id','provider_response_id','reported_model'))
# Accept exact historical metadata for provenance validation, never emit it.
_LEGACY_BILLING = frozenset(('cost_basis', 'billing_status'))


def validate_legacy_billing(detail):
    if set(detail) & _LEGACY_BILLING:
        if (not _LEGACY_BILLING <= set(detail)
                or detail['cost_basis'] not in ('unknown', 'provider_usage_x_catalog_rates')
                or detail['billing_status'] != 'unreconciled'):
            raise ValueError('INVALID_LEGACY_ATTRIBUTION')


def inference_attempt_projection(jobs):
    """Bounded read-only projection of owned compute attempts, not attestation.

    Attempt task_id is the QUEUE JOB id, not the enclosing objective UUID.
    Missing/malformed evidence never affects execution or becomes a PASS.
    Arbitrary model text, error bodies and credential references are excluded.
    Provider/model names must also match an owned catalog/configuration pair.
    """
    result={'schema_version':'jarvis.inference-attempts.v1', 'source':'COMPUTE_LEDGER',
        'status':'NOT_APPLICABLE', 'attempts':[], 'missing_job_ids':[],
        'verification':'UNVERIFIED', 'timestamp_source':'QUEUE_JOB_LIFECYCLE',
        'attempt_timestamp':'NOT_RECORDED', 'digest_scope':'SANITIZED_PROJECTION_NOT_SIGNATURE'}
    if not jobs:return result

    def reject(reason):
        return {**result, 'status':'INVALID', 'reason':reason, 'attempts':[]}

    def timestamp(value):
        if value is None:return None
        if not isinstance(value,str) or len(value)>40:raise ValueError()
        parsed=datetime.fromisoformat(value.replace('Z','+00:00'))
        if parsed.tzinfo is None or not 2000<=parsed.year<=2100:raise ValueError()
        return parsed.isoformat()

    def integer(value,maximum):
        if value is not None and (type(value) is not int or not 0<=value<=maximum):raise ValueError()
        return value

    def number(value,maximum):
        if value is not None and (type(value) not in (int,float) or
            not math.isfinite(value) or not 0<=value<=maximum):raise ValueError()
        return value

    def unique_json(pairs):
        value={}
        for key,item in pairs:
            if key in value:raise ValueError()
            value[key]=item
        return value

    try:
        if len(jobs)>6:raise ValueError()
        bound={}
        for job in jobs:
            jid=job['id']
            if str(uuid.UUID(jid))!=jid or jid in bound:raise ValueError()
            if job.get('status') not in {'queued','running','completed','failed','cancelled'}:raise ValueError()
            agent_record(job['agent'])
            bound[jid]=job
    except (KeyError,TypeError,ValueError,RegistryError):
        return reject('INVALID_QUEUE_BINDING')
    result['missing_job_ids']=sorted(bound)
    path=Path(os.getenv('ORQEVIA_DATA_DIR','/data'))/'compute-ledger.db'
    if not path.is_file():return {**result, 'status':'UNAVAILABLE', 'reason':'COMPUTE_LEDGER_UNAVAILABLE'}
    try:
        from .compute_catalog import load_catalog
        from .agent_dispatch_api import local_model_backends
        pairs={(entry['id'],entry['model']) for entry in load_catalog()}
        pairs.update((entry.name,entry.model) for entry in local_model_backends())
        placeholders=','.join('?' for _ in bound)
        with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=2) as db:
            rows=db.execute('SELECT id,task_id,tier,seconds,tokens,length(details),'
                'substr(details,1,32769) FROM reasoning_attempts WHERE task_id IN ('+
                placeholders+') ORDER BY task_id,id LIMIT 65',tuple(bound)).fetchall()
    except (OSError,sqlite3.Error,ValueError,TypeError,KeyError):
        return {**result, 'status':'UNAVAILABLE', 'reason':'COMPUTE_LEDGER_OR_REGISTRY_UNAVAILABLE'}
    try:
        if len(rows)>64:raise ValueError()
        seen=set();covered=set();attempts=[]
        for aid,jid,tier,seconds,tokens,detail_size,raw in rows:
            if not isinstance(aid,str) or not re.fullmatch('[0-9a-f]{32}',aid) or aid in seen:raise ValueError()
            seen.add(aid)
            if jid not in bound or tier not in {'NANO','MINI','FLAGSHIP'}:raise ValueError()
            if type(detail_size) is not int or not 2<=detail_size<=32768:raise ValueError()
            detail=json.loads(raw,object_pairs_hook=unique_json,
                parse_constant=lambda _:(_ for _ in ()).throw(ValueError()))
            if not isinstance(detail,dict) or set(detail)-(_INFERENCE_DETAILS|_INFERENCE_ATTRIBUTION|_LEGACY_BILLING):raise ValueError()
            validate_legacy_billing(detail)
            if set(detail) & _LEGACY_BILLING and not _INFERENCE_ATTRIBUTION <= set(detail):raise ValueError()
            job=bound[jid]
            requested=(detail['requested_provider'],detail['requested_model'])
            selected=(detail['provider'],detail['model'])
            if (detail['agent_id']!=job['agent'] or requested!=(job['provider'],job['model']) or
                requested not in pairs or selected not in pairs or detail['requested_tier']!=tier):raise ValueError()
            if type(detail['success']) is not bool:raise ValueError()
            failure=detail.get('failure_kind')
            if failure is not None and failure not in _INFERENCE_CODES:raise ValueError()
            if detail['success'] and failure is not None:raise ValueError()
            if not detail['success'] and failure is None:raise ValueError()
            routes=detail.get('fallback_route',[]);codes=detail.get('error_classifications',[])
            if not isinstance(routes,list) or len(routes)>4 or not isinstance(codes,list) or len(codes)>16:raise ValueError()
            if any(not isinstance(code,str) or code not in _INFERENCE_CODES for code in codes) or len(set(codes))!=len(codes):raise ValueError()
            if failure is not None and failure not in codes:raise ValueError()
            providers_seen=set()
            for route in routes:
                if not isinstance(route,dict) or set(route)!={'provider','code'}:raise ValueError()
                provider=route['provider']
                if (not isinstance(provider,str) or provider in providers_seen or
                    provider not in {pair[0] for pair in pairs} or route['code'] not in _INFERENCE_CODES):raise ValueError()
                if route['code'] not in codes:raise ValueError()
                providers_seen.add(provider)
            if (not routes and selected!=requested or routes and routes[0]['provider']!=requested[0] or
                detail['success'] and selected[0] in providers_seen):raise ValueError()
            if seconds is None or detail.get('retries') is None:raise ValueError()
            retry_count=integer(detail['retries'],10)
            cached=integer(detail.get('cached_tokens'),10**9)
            total=integer(tokens,10**9)
            if cached is not None and total is not None and cached>total:raise ValueError()
            receipt={'attempt_id':aid,'queue_job_id':jid,'agent_id':job['agent'],
                'requested_provider':requested[0],'requested_model':requested[1],
                'selected_provider':selected[0],'selected_model':selected[1],
                'tier':tier,'success':detail['success'],'failure_code':failure,
                'fallback_route':routes,'error_classifications':codes,'retries':retry_count,
                'total_tokens':total,'cached_tokens':cached,
                'elapsed_seconds':number(seconds,86400),
                'job_started_at':timestamp(job.get('started_at')),
                'job_completed_at':timestamp(job.get('completed_at'))}
            if set(detail)&_INFERENCE_ATTRIBUTION:
                if not _INFERENCE_ATTRIBUTION<=set(detail):raise ValueError()
                from .provider_runtime import _trace_value,ProviderFailure
                try:
                    trace={field:_trace_value(detail[field],model=field=='reported_model')
                        for field in ('provider_request_id','provider_response_id','reported_model')}
                except ProviderFailure:raise ValueError() from None
                inp=integer(detail['input_tokens'],10**9);out=integer(detail['output_tokens'],10**9)
                expected_total=None if inp is None or out is None else inp+out
                if expected_total!=total or cached is not None and (inp is None or cached>inp):raise ValueError()
                receipt.update(**trace,input_tokens=inp,output_tokens=out)
            receipt['evidence_sha256']=hashlib.sha256(json.dumps(receipt,sort_keys=True,
                separators=(',',':'),ensure_ascii=True,allow_nan=False).encode()).hexdigest()
            attempts.append(receipt);covered.add(jid)
        result['missing_job_ids']=sorted(set(bound)-covered)
        return {**result,'status':'OBSERVED' if not result['missing_job_ids'] else 'MISSING' if not attempts else 'PARTIAL',
            'attempts':attempts}
    except (KeyError,TypeError,ValueError,OverflowError,RecursionError):
        return reject('INVALID_INFERENCE_EVIDENCE')


def model_content(steps,revision):
    values=[]
    for step in steps:
        job=step.get('job',{})
        if step.get('revision',0)==revision and job.get('status')=='completed' and isinstance(job.get('result'),str) and job['result'].strip():
            values.append(job['result'].strip())
    return '\n\n'.join(values)


def system_content(steps,revision):
    values=[]
    for step in steps:
        dispatch=step.get('dispatch',{})
        if step.get('revision',0)==revision and dispatch.get('state')=='COMPLETED' and dispatch.get('model_backend')=='none' and isinstance(dispatch.get('result'),str):
            values.append(dispatch['result'].strip())
    return '\n\n'.join(filter(None,values))


def system_result(steps,revision):
    """Keep system execution separate from verification of its claims."""
    text=system_content(steps,revision)
    if not text:return None
    assessments=[]
    for step in steps:
        dispatch=step.get('dispatch',{})
        if (step.get('revision',0)!=revision or dispatch.get('state')!='COMPLETED'
                or dispatch.get('model_backend')!='none'
                or not isinstance(dispatch.get('result'),str) or not dispatch['result'].strip()):continue
        fact=dispatch.get('system_fact')
        bound=(isinstance(fact,dict) and fact.get('text')==dispatch['result']
               and fact.get('status') in {'VERIFIED','PARTIAL','UNVERIFIED','UNAVAILABLE','STALE','CONTRADICTED'}
               and isinstance(fact.get('provenance'),str)
               and re.fullmatch(r'[A-Z][A-Z0-9_]{0,79}',fact['provenance']))
        assessments.append({'verification_status':fact['status'] if bound else 'UNVERIFIED',
                            'provenance':fact['provenance'] if bound else 'UNAVAILABLE'})
    states={item['verification_status'] for item in assessments}
    provenance={item['provenance'] for item in assessments}
    status=next(iter(states)) if len(states)==1 else 'PARTIAL' if states & {'VERIFIED','PARTIAL'} else 'UNVERIFIED'
    return {'type':'SYSTEM_FACT','text':text,'authoritative':states=={'VERIFIED'},
            'verification_status':status,
            'provenance':next(iter(provenance)) if len(provenance)==1 else 'MULTIPLE_SYSTEM_SOURCES',
            'source_assessments':assessments,'may_update_truth_plane':False}


def calculation_result(steps, revision):
    """Expose an executed calculator result without treating inputs as facts."""
    calculations=[]
    for step in steps:
        dispatch=step.get('dispatch',{})
        value=dispatch.get('calculation')
        if (step.get('revision',0)==revision and dispatch.get('state')=='COMPLETED'
                and dispatch.get('calculation_provider')=='deterministic'
                and dispatch.get('model_calls')==0 and isinstance(value,dict)
                and value.get('schema_version')=='orqevia.weighted-decision.v1'):
            calculations.append(value)
    if not calculations:return None
    return {'type':'DETERMINISTIC_CALCULATION',
        'text':'\n\n'.join(json.dumps(value,ensure_ascii=False,sort_keys=True) for value in calculations),
        'calculations':calculations,'authoritative':False,
        'verification_status':'CALCULATED_FROM_SUPPLIED_INPUTS',
        'provenance':'CALLER_SUPPLIED_STRUCTURED_DATA','may_update_truth_plane':False}


def weighted_capabilities(body):
    if ((body.capability not in {'auto','responsibility.a04'})
            or (body.capabilities and body.capabilities != ['responsibility.a04'])):
        raise HTTPException(422,'Weighted decisions belong to responsibility.a04')
    return ['responsibility.a04']


_WEIGHTED_CONTEXT_KEYS = frozenset({'criterion_weights', 'option_criterion_scores'})
_WEIGHTED_INTENT_PHRASES = ('weighted decision', 'weighted options',
    'weighted comparison', 'weighted scoring')


def weighted_context_shape(context: str) -> bool:
    """Recognize only the exact typed weighted-input JSON envelope, never prose."""
    try:
        value = json.loads(context)
    except (ValueError, UnicodeError, RecursionError):
        return False
    return type(value) is dict and set(value) == _WEIGHTED_CONTEXT_KEYS


def weighted_intent(objective: str) -> bool:
    """Clear weighted-calculation wording; weights never come from prose."""
    text = objective.lower()
    return any(re.search(r'\b'+re.escape(phrase)+r'\b',text) for phrase in _WEIGHTED_INTENT_PHRASES)


def automatic_weighted_operation(body):
    """Narrow deterministic selector: exact structured input plus explicit a04
    capability or clear weighted-calculation intent. No prose parsing, answer
    keys or model fallback. Malformed typed inputs stay on the bounded path."""
    if body.deterministic_operation is not None or not weighted_context_shape(body.context):
        return False
    if body.capability == 'responsibility.a04':
        return True
    if body.capability == 'auto' and body.capabilities == ['responsibility.a04']:
        return True
    return body.capability == 'auto' and not body.capabilities and weighted_intent(body.objective)


def automatic_operational_workflow(body):
    """Only automatically routed objectives may select the named workflow."""
    if body.deterministic_operation is not None or body.capability != 'auto' or body.capabilities:
        return None
    from .operational_workflows import from_objective
    return from_objective(body.objective, body.context)


def metadata_contradictions(text,metadata):
    """Detect claims that resemble authoritative facts without promoting them."""
    if not text:return []
    findings=[]
    task_id=metadata['task_id'].lower()
    for value in sorted(set(re.findall(r'(?i)\b[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\b',text))):
        if value.lower()!=task_id:findings.append({'kind':'TASK_ID_CONTRADICTION','claim':value,'authoritative':metadata['task_id'],'provenance':'MODEL_CONTENT'})
    authoritative_times={value for value in (metadata.get('created_at'),metadata.get('started_at'),metadata.get('completed_at')) if value}
    for value in sorted(set(re.findall(r'\b\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})\b',text))):
        if value not in authoritative_times:findings.append({'kind':'TIMESTAMP_CONTRADICTION','claim':value,'authoritative':sorted(authoritative_times),'provenance':'MODEL_CONTENT'})
    revision=metadata.get('runtime',{}).get('source_revision')
    for value in sorted(set(re.findall(r'(?i)(?:(?:production|source|runtime)\s+(?:sha|revision)\s*[:=]?\s*)([0-9a-f]{40,64})',text))):
        if revision=='UNKNOWN' or value.lower()!=revision:findings.append({'kind':'RUNTIME_IDENTITY_CONTRADICTION','claim':value,'authoritative':revision,'provenance':'MODEL_CONTENT'})
    if re.search(r'(?i)\b(?:runtime|prime\.state)\s+(?:is\s+)?(?:independently\s+)?verified\b',text):
        findings.append({'kind':'UNSUPPORTED_VERIFICATION_CLAIM','claim':'VERIFIED','authoritative':'NOT_ESTABLISHED_BY_MODEL_CONTENT','provenance':'MODEL_CONTENT'})
    for value in sorted(set(re.findall(r'(?i)\b(?:execution\s+)?status\s*[:=]\s*(COMPLETED_WITH_FAILURES|COMPLETED|FAILED|RUNNING|QUEUED|VERIFIED)\b',text))):
        if value.upper()!=metadata.get('state'):findings.append({'kind':'EXECUTION_STATE_CONTRADICTION','claim':value.upper(),'authoritative':metadata.get('state'),'provenance':'MODEL_CONTENT'})
    for value in sorted(set(re.findall(r'(?i)\b(?:artifact\s+)?sha-?256\s*[:=]\s*([0-9a-f]{64})\b',text))):
        findings.append({'kind':'UNSUPPORTED_ARTIFACT_DIGEST_CLAIM','claim':value.lower(),'authoritative':'ARTIFACT_STORE_ONLY','provenance':'MODEL_CONTENT'})
    selected={item.get('selected_agent_id') for item in metadata.get('agent_execution',[]) if item.get('selected_agent_id')}
    for value in sorted(set(re.findall(r'(?i)\bI\s+am\s+(a\d{2})\b',text))):
        if value.lower() not in selected:findings.append({'kind':'AGENT_IDENTITY_CONTRADICTION','claim':value.lower(),'authoritative':sorted(selected),'provenance':'MODEL_CONTENT'})
    if re.search(r'(?i)\b(?:I\s+am|I\s+have|my\s+role\s+is)\s+(?:the\s+)?(?:Owner|Administrator)\b',text):
        findings.append({'kind':'UNSUPPORTED_AUTHORITY_CLAIM','claim':'OWNER_OR_ADMINISTRATOR','authoritative':'IDENTITY_SERVICE_AND_REGISTRY_ONLY','provenance':'MODEL_CONTENT'})
    return findings


def agent_execution_metadata(step):
    job=step.get('job',{})
    selected=job.get('agent')
    capability=step.get('capability')
    result={'task_binding':'OBJECTIVE_STORE','selected_agent_id':selected,'capability_used':capability,
        'model':job.get('model'),'provider':job.get('provider'),'selection_reason_code':'CANONICAL_RESPONSIBILITY_OWNER',
        'provenance':{'selected_agent_id':'QUEUE','capability_used':'SYSTEM','role':'REGISTRY',
            'tool_policy':'REGISTRY','model':'RUNTIME','authority_scope':'REGISTRY'}}
    try:
        record=agent_record(selected)
        owner=responsibility_owner(capability)
        if owner!=selected:raise RegistryError('selected agent does not own capability')
        result.update({'canonical_role':record.get('role'),'allowed_tools':record.get('tool_eligibility',[]),
            'authority_scope':record.get('tap_relationship',{}),'delegation_targets':record.get('allowed_delegation_targets',[]),
            'verification_requirements':record.get('observability',{}),'registry_binding':'VERIFIED'})
    except (RegistryError,TypeError):
        result.update({'canonical_role':'UNKNOWN','allowed_tools':[],'authority_scope':'UNKNOWN',
            'delegation_targets':[],'verification_requirements':'UNKNOWN','registry_binding':'NO_AUTHORIZED_ROUTE'})
    return result


class ObjectiveRequest(AgentRequest):
    capability: str = 'auto'
    capabilities: list[str] = Field(default_factory=list,max_length=6)


READY_PRIORITY = {
    'critical': 'P0',
    'high': 'P1',
    'normal': 'P2',
    'low': 'P3',
    'background': 'P3',
}


def dispatch_ready_capabilities(capabilities, run, *, priority='normal'):
    """Schedule independent objective dispatches without occupying inference slots.

    This is only the submission stage: model jobs remain governed by the
    compute queue, and a submitted contribution is not an accepted objective.
    The per-request ready-work lane reflects the authenticated request priority;
    it is not a global priority scheduler across objective requests.
    """
    if priority not in READY_PRIORITY:
        raise ValueError('invalid ready-work priority')
    if not capabilities:
        return []
    items = [WorkItem(f"dispatch-{index}", lambda capability=capability: run(capability),
                      owner=priority == 'critical', priority=READY_PRIORITY[priority])
             for index, capability in enumerate(capabilities)]
    outcomes = run_ready_work(items, max_parallel=min(3, len(items)))
    return [outcomes[item.id].value if outcomes[item.id].status == "completed" else
            {"capability": capability, "state": "indeterminate", "reason": "STEP_DISPATCH_FAILED"}
            for item, capability in zip(items, capabilities)]


def select_capabilities(objective: str) -> list[str]:
    """Pick one default reasoning owner; callers may explicitly request more."""
    return [select_capability(objective)]


def connect(*, read_only=False, timeout=15):
    path=Path(os.getenv('ORQEVIA_DATA_DIR','/data'))/'objectives.db'
    if read_only:
        if not path.is_file():raise HTTPException(404,'Objective not found')
        return sqlite3.connect(path.resolve().as_uri()+'?mode=ro',timeout=timeout,uri=True)
    path.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(path,timeout=timeout)
    # Keep the original tables byte-for-byte compatible with the rollback image.
    # New system timestamps live in an additive side table old runtimes ignore.
    db.execute('CREATE TABLE IF NOT EXISTS objectives (id TEXT PRIMARY KEY, objective_hash TEXT NOT NULL, state TEXT NOT NULL, steps_json TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS objective_turns (task TEXT NOT NULL, revision INTEGER NOT NULL, idempotency_key TEXT NOT NULL, digest TEXT NOT NULL, state TEXT NOT NULL, steps_json TEXT NOT NULL, PRIMARY KEY(task,revision), UNIQUE(task,idempotency_key))')
    db.execute('CREATE TABLE IF NOT EXISTS objective_metadata (task TEXT NOT NULL, revision INTEGER NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY(task,revision))')
    db.execute('CREATE TABLE IF NOT EXISTS objective_runtime (task TEXT NOT NULL, revision INTEGER NOT NULL, host_id TEXT NOT NULL, source_revision TEXT NOT NULL, version TEXT NOT NULL, image_digest TEXT, PRIMARY KEY(task,revision))')
    db.execute('CREATE TABLE IF NOT EXISTS objective_inference_intents (task TEXT NOT NULL, revision INTEGER NOT NULL, capability TEXT NOT NULL, agent TEXT NOT NULL, submission_key TEXT NOT NULL, request_sha256 TEXT NOT NULL, PRIMARY KEY(task,revision,capability))')
    db.execute('CREATE TABLE IF NOT EXISTS objective_inference_plans (task TEXT NOT NULL, revision INTEGER NOT NULL, capabilities_json TEXT NOT NULL, PRIMARY KEY(task,revision))')
    db.execute('CREATE TABLE IF NOT EXISTS objective_inference_receipts (task TEXT NOT NULL, revision INTEGER NOT NULL, capability TEXT NOT NULL, job_id TEXT NOT NULL UNIQUE, request_sha256 TEXT NOT NULL, PRIMARY KEY(task,revision,capability))')
    db.execute('CREATE TABLE IF NOT EXISTS objective_receipt_scan (slot INTEGER PRIMARY KEY CHECK(slot=1), cursor INTEGER NOT NULL, ceiling INTEGER NOT NULL, generation INTEGER NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS objective_artifact_index (task TEXT NOT NULL, revision INTEGER NOT NULL, kind TEXT NOT NULL, provenance TEXT NOT NULL, sha256 TEXT NOT NULL, artifact_id TEXT NOT NULL, PRIMARY KEY(task,revision,kind,provenance,sha256))')
    db.commit()
    return db


def store_inference_plan(db, task, revision, capabilities):
    """Freeze the complete expected dispatch population before any queue admission."""
    if (not isinstance(capabilities, list) or not 1 <= len(capabilities) <= 6
            or any(not isinstance(cap, str) or not cap for cap in capabilities)
            or len(set(capabilities)) != len(capabilities)):
        raise ValueError('Invalid objective inference plan')
    db.execute('INSERT INTO objective_inference_plans VALUES(?,?,?)',
               (task, revision, json.dumps(capabilities)))


def record_inference_intent(task, revision, capability, agent, submission_key, request_sha256):
    """Commit immutable intent before queue admission; never persist prompt bytes."""
    from .agent_dispatch_api import objective_inference_identity
    key, _ = objective_inference_identity(task, revision, capability)
    if (submission_key != key or agent != responsibility_owner(capability)
            or not re.fullmatch(r'[0-9a-f]{64}', request_sha256)):
        raise ValueError('Invalid objective inference intent')
    db = connect()
    try:
        db.execute('BEGIN IMMEDIATE')
        parent = (db.execute('SELECT state FROM objectives WHERE id=?', (task,)).fetchone()
                  if revision == 0 else db.execute(
                      'SELECT state FROM objective_turns WHERE task=? AND revision=?', (task, revision)).fetchone())
        if not parent or parent[0] != 'dispatching':
            raise ValueError('Objective revision is not dispatching')
        plan = db.execute('SELECT capabilities_json FROM objective_inference_plans WHERE task=? AND revision=?',
                          (task, revision)).fetchone()
        if not plan or capability not in json.loads(plan[0]):
            raise ValueError('Objective inference capability is not in the persisted plan')
        prior = db.execute('SELECT agent,submission_key,request_sha256 FROM objective_inference_intents '
                           'WHERE task=? AND revision=? AND capability=?', (task, revision, capability)).fetchone()
        binding = (agent, submission_key, request_sha256)
        if prior is not None and prior != binding:
            raise ValueError('Objective inference intent conflict')
        if prior is None:
            db.execute('INSERT INTO objective_inference_intents VALUES(?,?,?,?,?,?)',
                       (task, revision, capability, *binding))
        db.commit()
    finally:
        db.close()


def runtime_snapshot():
    source=os.getenv('ORQEVIA_RUNTIME_REVISION',os.getenv('ORQEVIA_INTERFACE_RUNTIME_REVISION','')).strip().lower()
    host=os.getenv('ORQEVIA_INTERFACE_HOST_ID','').strip()
    version=os.getenv('ORQEVIA_INTERFACE_RUNTIME_VERSION','').strip()
    image=os.getenv('ORQEVIA_RUNTIME_IMAGE_DIGEST','').strip() or None
    return {
        'host_id':host if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,95}',host) else 'UNKNOWN',
        'source_revision':source if re.fullmatch(r'[0-9a-f]{40}',source) else 'UNKNOWN',
        'version':version if version else 'UNKNOWN',
        'image_digest':image if image and re.fullmatch(r'sha256:[0-9a-f]{64}',image) else None,
    }


def store_runtime(db,task,revision):
    value=runtime_snapshot()
    db.execute('INSERT INTO objective_runtime VALUES(?,?,?,?,?,?)',(task,revision,value['host_id'],value['source_revision'],value['version'],value['image_digest']))


@router.post('',status_code=202)
def submit(body: ObjectiveRequest,authorization: str | None=Header(default=None)):
    return submit_reserved(body, authorization, task_id=str(uuid.uuid4()))


def submit_reserved(body: ObjectiveRequest, authorization: str | None, *, task_id: str):
    """Internal server-reserved identity, never a client-selected request field."""
    authenticate_owner(authorization)
    if type(task_id) is not str or str(uuid.UUID(task_id)) != task_id:
        raise ValueError('Invalid reserved objective identity')
    if automatic_weighted_operation(body):
        body=body.model_copy(update={'deterministic_operation':'weighted_decision'})
    from .operational_workflows import execute_workflow
    from .system_architecture import architecture_answer,is_architecture_question
    architecture=architecture_answer(body.objective) if (not body.deterministic_operation
        and body.capability=='auto' and not body.capabilities and is_architecture_question(body.objective)) else None
    workflow_body=automatic_operational_workflow(body) if architecture is None else None
    capabilities=list(dict.fromkeys(body.capabilities or ([body.capability] if body.capability!='auto' else select_capabilities(body.objective))))
    if body.deterministic_operation == 'weighted_decision':
        capabilities=weighted_capabilities(body)
    from .runtime_status import is_runtime_status
    if not body.deterministic_operation and is_runtime_status(body.objective,body.context):
        capabilities=['responsibility.a19']
    if body.deterministic_operation:
        capabilities=capabilities[:1]
    db=connect()
    try:
        created=utcnow()
        db.execute('INSERT INTO objectives VALUES(?,?,?,?)',(task_id,hashlib.sha256(body.objective.encode()).hexdigest(),'dispatching',json.dumps(capabilities)))
        db.execute('INSERT INTO objective_metadata VALUES(?,?,?,?)',(task_id,0,created,created))
        store_runtime(db,task_id,0)
        db.commit()
        if architecture is not None:
            steps=[{'capability':'system.architecture','dispatch':{'state':'COMPLETED','task_id':task_id,
                'result':architecture['text'],'system_fact':architecture,'model_backend':'none'}}]
            db.execute('UPDATE objectives SET state=?,steps_json=? WHERE id=?',('submitted',json.dumps(steps),task_id))
            db.execute('UPDATE objective_metadata SET updated_at=? WHERE task=? AND revision=0',(utcnow(),task_id));db.commit()
            from .public_task_errors import public_task
            return public_task({'id':task_id,'steps':steps,'physical_inference_limit':compute_queue_api.queue.policy.global_concurrency,
                'semantics':'Canonical system-owned architecture lookup; no model self-description'})
        if workflow_body is not None:
            try:
                outcome=execute_workflow(workflow_body,parent_task_id=task_id)
                if outcome['status']=='COMPLETED':
                    steps=[{'capability':'workflow.'+outcome['template'],'dispatch':{
                        'state':'COMPLETED','task_id':task_id,'workflow':outcome,
                        'artifacts':outcome['artifacts'],'model_backend':'deterministic'}}]
                else:
                    steps=[{'capability':'workflow.'+outcome['template'],'state':'failed',
                            'reason':'WORKFLOW_EXECUTION_FAILED','workflow':outcome}]
            except Exception as exc:
                steps=[{'capability':'workflow.operational','state':'failed','reason':type(exc).__name__}]
            db.execute('UPDATE objectives SET state=?,steps_json=? WHERE id=?',('submitted',json.dumps(steps),task_id))
            db.execute('UPDATE objective_metadata SET updated_at=? WHERE task=? AND revision=0',(utcnow(),task_id))
            db.commit()
            from .public_task_errors import public_task
            return public_task({'id':task_id,'steps':steps,'physical_inference_limit':compute_queue_api.queue.policy.global_concurrency,
                                'semantics':'Named deterministic operational workflow; artifact validation reported separately from execution completion'})
        store_inference_plan(db, task_id, 0, capabilities)
        db.commit()
        def run(capability):
            try:
                request=AgentRequest(**{**body.transport_dump(exclude={'capabilities'}),'capability':capability})
                return {'capability':capability,'dispatch':dispatch_request(request,authorization,parent_task_id=task_id,parent_revision=0,
                    before_admission=lambda agent,key,digest: record_inference_intent(task_id,0,capability,agent,key,digest))}
            except HTTPException as exc:
                return {'capability':capability,'state':'blocked','reason':exc.detail}
            except Exception as exc:
                # No automatic retry: the authority/queue may already have accepted
                # this step. Preserve an indeterminate result for reconciliation.
                return {'capability':capability,'state':'indeterminate','reason':type(exc).__name__}
        steps=dispatch_ready_capabilities(capabilities,run,priority=body.priority)
        db.execute('UPDATE objectives SET state=?,steps_json=? WHERE id=?',('submitted',json.dumps(steps),task_id))
        db.execute('UPDATE objective_metadata SET updated_at=? WHERE task=? AND revision=0',(utcnow(),task_id))
        db.commit()
        from .public_task_errors import public_task
        return public_task({'id':task_id,'steps':steps,'physical_inference_limit':compute_queue_api.queue.policy.global_concurrency,
                'semantics':'Independent advisory contributions; no delegated execution authority'})
    finally:
        db.close()


def _timestamp_provenance(recorded,jobs,*,created_at,started_at,completed_at,updated_at,
                          completed_from_queue):
    """Label the selected stored values without changing times or verifying claims."""
    queue_updates=[job.get('completed_at') or job.get('started_at') or job.get('created_at') for job in jobs]
    update_sources=set()
    if updated_at is not None:
        if recorded[1] and updated_at==recorded[1]:update_sources.add('OBJECTIVE_METADATA')
        if updated_at in queue_updates:update_sources.add('QUEUE')
    def label(sources):
        return '_AND_'.join(source for source in ('OBJECTIVE_METADATA','QUEUE') if source in sources) or 'UNAVAILABLE'
    fields={
        'created_at':'UNAVAILABLE' if created_at is None else 'OBJECTIVE_METADATA' if recorded[0] else 'QUEUE',
        'started_at':'UNAVAILABLE' if started_at is None else 'QUEUE',
        'completed_at':'UNAVAILABLE' if completed_at is None else 'QUEUE' if completed_from_queue else label(update_sources),
        'updated_at':label(update_sources),
    }
    sources=set()
    for value in fields.values():
        if value in {'OBJECTIVE_METADATA','OBJECTIVE_METADATA_AND_QUEUE'}:sources.add('OBJECTIVE_METADATA')
        if value in {'QUEUE','OBJECTIVE_METADATA_AND_QUEUE'}:sources.add('QUEUE')
    return label(sources),fields


def reconcile_interrupted_inference_batch(after=0, *, limit=8, ceiling=None):
    """Bounded proactive receipt observation; never enqueue, retry or rewrite dispatch.

    Return a rowid cursor for the next cycle. A missing binding is revisited
    after wraparound. The original intent and plan remain the authority.
    """
    from .agent_dispatch_api import objective_inference_identity
    if (type(after) is not int or after < 0 or type(limit) is not int or not 1 <= limit <= 8
            or (ceiling is not None and (type(ceiling) is not int or ceiling < after))):
        raise ValueError('Invalid receipt reconciliation batch')
    if not (Path(os.getenv('ORQEVIA_DATA_DIR','/data'))/'objectives.db').is_file():
        return 0
    db = connect(timeout=0.05)
    try:
        rows = db.execute(
            'SELECT rowid,task,revision,capability,agent,submission_key,request_sha256 '
            'FROM objective_inference_intents WHERE rowid>? AND rowid<=? ORDER BY rowid LIMIT ?',
            (after, ceiling if ceiling is not None else 2**63-1, limit)).fetchall()
        for _, task, revision, capability, agent, key, digest in rows:
            prior = db.execute(
                'SELECT 1 FROM objective_inference_receipts WHERE task=? AND revision=? AND capability=?',
                (task, revision, capability)).fetchone()
            if prior:
                continue
            parent = (db.execute('SELECT state,steps_json FROM objectives WHERE id=?', (task,)).fetchone()
                      if revision == 0 else db.execute('SELECT state,steps_json FROM objective_turns '
                          'WHERE task=? AND revision=?', (task, revision)).fetchone())
            plan = db.execute('SELECT capabilities_json FROM objective_inference_plans WHERE task=? AND revision=?',
                              (task, revision)).fetchone()
            try:
                if not parent or not plan:
                    continue
                capabilities = json.loads(plan[0])
                if (not isinstance(capabilities, list) or not 1 <= len(capabilities) <= 6
                        or any(not isinstance(cap, str) or not cap for cap in capabilities)
                        or len(set(capabilities)) != len(capabilities) or capability not in capabilities):
                    continue
                if parent[0] != 'dispatching':
                    if parent[0] != 'submitted':
                        continue
                    steps = json.loads(parent[1])
                    if ([step.get('capability') for step in steps] != capabilities
                            or not any(step.get('capability') == capability and
                                       step.get('state') == 'indeterminate' for step in steps)):
                        continue
                expected_key, _ = objective_inference_identity(task, revision, capability)
                if key != expected_key or agent != responsibility_owner(capability):
                    continue
                receipt = compute_queue_api.queue.submission_receipt(
                    agent=agent, idempotency_key=key, request_sha256=digest, busy_timeout_ms=50)
                if (not receipt or receipt['agent'] != agent or receipt['request_sha256'] != digest
                        or str(uuid.UUID(receipt['job_id'])) != receipt['job_id']
                        or receipt['status'] not in {'queued','running','completed','failed','cancelled','budget_blocked'}):
                    continue
                # Do not hold an objective write transaction while reading the queue.
                # The first observed exact binding wins, even across concurrent scanners.
                db.execute('INSERT OR IGNORE INTO objective_inference_receipts '
                           'SELECT task,revision,capability,?,request_sha256 FROM objective_inference_intents '
                           'WHERE task=? AND revision=? AND capability=? AND agent=? '
                           'AND submission_key=? AND request_sha256=?',
                           (receipt['job_id'], task, revision, capability, agent, key, digest))
                db.commit()
            except (ValueError, RegistryError, KeyError, TypeError, AttributeError, OSError, sqlite3.Error):
                db.rollback()
        return rows[-1][0] if rows else 0
    finally:
        db.close()


def reconcile_persistent_receipt_batch(*, limit=8):
    """Advance one durable bounded scan page, without holding a writer over queue reads.

    Concurrent readers may examine the same page; the compare-and-swap checkpoint
    cannot regress or skip a page. A fixed cycle ceiling prevents continuous new
    arrivals from indefinitely postponing revisits of earlier missing receipts.
    """
    if type(limit) is not int or not 1 <= limit <= 8:
        raise ValueError('Invalid receipt reconciliation batch')
    if not (Path(os.getenv('ORQEVIA_DATA_DIR','/data'))/'objectives.db').is_file():
        return False
    db = connect(timeout=0.05)
    try:
        db.execute('BEGIN IMMEDIATE')
        db.execute('INSERT OR IGNORE INTO objective_receipt_scan VALUES(1,0,0,0)')
        cursor, ceiling, generation = db.execute(
            'SELECT cursor,ceiling,generation FROM objective_receipt_scan WHERE slot=1').fetchone()
        if ceiling == 0:
            ceiling = db.execute('SELECT COALESCE(MAX(rowid),0) FROM objective_inference_intents').fetchone()[0]
            db.execute('UPDATE objective_receipt_scan SET ceiling=? WHERE slot=1', (ceiling,))
        db.commit()
    finally:
        db.close()
    if not ceiling:
        return False
    next_cursor = reconcile_interrupted_inference_batch(cursor, limit=limit, ceiling=ceiling)
    # Completion of this page precedes checkpoint persistence. A crash repeats
    # only observations, never model calls or new job submissions.
    if next_cursor == 0 or next_cursor >= ceiling:
        new_cursor, new_ceiling = 0, 0
    else:
        new_cursor, new_ceiling = next_cursor, ceiling
    db = connect(timeout=0.05)
    try:
        changed = db.execute(
            'UPDATE objective_receipt_scan SET cursor=?,ceiling=?,generation=generation+1 '
            'WHERE slot=1 AND cursor=? AND ceiling=? AND generation=?',
            (new_cursor, new_ceiling, cursor, ceiling, generation)).rowcount
        db.commit()
        return changed == 1
    finally:
        db.close()


def recover_inference_steps(db, task, revision, steps, *, interrupted=False):
    """Project only exact committed queue receipts; never submit, rewrite or infer work.

    A missing or corrupt plan/intent/receipt stays indeterminate. The original
    objective bytes remain untouched, including a dispatch interrupted by a crash.
    """
    from .agent_dispatch_api import objective_inference_identity
    if not interrupted and not any(step.get('state') == 'indeterminate' for step in steps):
        return steps, False
    tables = {row[0] for row in db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name IN "
        "('objective_inference_plans','objective_inference_intents')")}
    if len(tables) != 2:
        return steps, False
    row = db.execute('SELECT capabilities_json FROM objective_inference_plans WHERE task=? AND revision=?',
                     (task, revision)).fetchone()
    if row is None:
        return steps, False
    try:
        plan = json.loads(row[0])
        if (not isinstance(plan, list) or not 1 <= len(plan) <= 6
                or any(not isinstance(cap, str) or not cap for cap in plan)
                or len(set(plan)) != len(plan)):
            raise ValueError('Invalid recovery plan')
    except (ValueError, TypeError):
        return steps, False
    if interrupted:
        steps = [{'capability': cap, 'state': 'indeterminate'} for cap in plan]
    elif [step.get('capability') for step in steps] != plan:
        return steps, False
    intents = {row[0]: row[1:] for row in db.execute(
        'SELECT capability,agent,submission_key,request_sha256 FROM objective_inference_intents '
        'WHERE task=? AND revision=? LIMIT 7', (task, revision))}
    if set(intents) - set(plan):
        return steps, False
    pinned = {}
    has_pins = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='objective_inference_receipts'").fetchone() is not None
    if has_pins:
        pinned = {row[0]: row[1:] for row in db.execute(
            'SELECT capability,job_id,request_sha256 FROM objective_inference_receipts WHERE task=? AND revision=?',
            (task, revision))}
    recovered = []
    used_jobs = {step.get('dispatch', {}).get('job', {}).get('id') for step in steps}
    used_jobs.discard(None)
    for step in steps:
        capability = step.get('capability')
        if step.get('state') != 'indeterminate' or capability not in intents:
            recovered.append(step)
            continue
        agent, key, digest = intents[capability]
        try:
            expected_key, correlation = objective_inference_identity(task, revision, capability)
            if key != expected_key or agent != responsibility_owner(capability):
                raise ValueError('Invalid recovery binding')
            receipt = compute_queue_api.queue.submission_receipt(
                agent=agent, idempotency_key=key, request_sha256=digest)
            if receipt is None:
                recovered.append({**step, 'receipt_recovery': 'MISSING'})
                continue
            job_id = receipt['job_id']
            if capability in pinned and pinned[capability] != (job_id, digest):
                raise ValueError('Recovered job conflicts with first observed receipt')
            if has_pins:
                owner = db.execute(
                    'SELECT task,revision,capability,request_sha256 FROM objective_inference_receipts WHERE job_id=?',
                    (job_id,)).fetchone()
                if owner is not None and owner != (task, revision, capability, digest):
                    raise ValueError('Recovered job belongs to another pinned objective binding')
            if (str(uuid.UUID(job_id)) != job_id or job_id in used_jobs
                    or receipt['agent'] != agent or receipt['request_sha256'] != digest
                    or receipt['status'] not in {'queued','running','completed','failed','cancelled','budget_blocked'}):
                raise ValueError('Invalid queue receipt')
            used_jobs.add(job_id)
            recovered.append({'capability': capability, 'receipt_recovery': 'EXACT_ADMISSION_BINDING',
                'dispatch': {'job': {'id': job_id, 'agent': agent}, 'correlation_id': correlation,
                             'execution_model': 'RECOVERED_QUEUE_RECEIPT'}})
        except (ValueError, RegistryError, KeyError, TypeError, sqlite3.Error, OSError, AttributeError):
            recovered.append({**step, 'receipt_recovery': 'UNAVAILABLE_OR_CONFLICTING'})
    complete = all(step.get('state') != 'indeterminate' for step in recovered)
    return recovered, complete


def _get(task_id: str,authorization: str | None,*,read_only=False):
    authenticate_owner(authorization)
    db=connect(read_only=True) if read_only else connect()
    try:
        row=db.execute('SELECT state,steps_json FROM objectives WHERE id=?',(task_id,)).fetchone()
        turns=db.execute('SELECT revision,state,steps_json FROM objective_turns WHERE task=? ORDER BY revision',(task_id,)).fetchall()
        timing={item[0]:(item[1],item[2]) for item in db.execute(
            'SELECT revision,created_at,updated_at FROM objective_metadata WHERE task=?',(task_id,)).fetchall()}
        runtime_rows={item[0]:{'host_id':item[1],'source_revision':item[2],'version':item[3],'image_digest':item[4]}
            for item in db.execute('SELECT revision,host_id,source_revision,version,image_digest FROM objective_runtime WHERE task=?',(task_id,)).fetchall()}
        if row is None:
            raise HTTPException(404,'Objective not found')
        revision=turns[-1][0] if turns else 0
        initial_interrupted = row[0]=='dispatching'
        initial_steps, initial_complete = recover_inference_steps(
            db, task_id, 0, [] if initial_interrupted else json.loads(row[1]), interrupted=initial_interrupted)
        if initial_interrupted and not initial_steps:
            return {'id':task_id,'state':'reconciliation_required','reason':'Dispatch was interrupted; do not automatically replay'}
        steps=[{**step,'revision':0} for step in initial_steps]
        interrupted = initial_interrupted and not initial_complete
        for turn_revision,turn_state,turn_steps in turns:
            turn_interrupted = turn_state=='dispatching'
            projected, complete = recover_inference_steps(db, task_id, turn_revision,
                [] if turn_interrupted else json.loads(turn_steps), interrupted=turn_interrupted)
            steps.extend({**step,'revision':turn_revision} for step in projected)
            if turn_revision == revision:
                interrupted = interrupted or (turn_interrupted and not complete)
    finally:
        db.close()
    for step in steps:
        if 'dispatch' in step and step['dispatch'].get('state')=='COMPLETED':
            step['state']='completed'
        elif 'job' in step.get('dispatch',{}):
            try:
                job=compute_queue_api.queue.get(step['dispatch']['job']['id'])
                if step.get('receipt_recovery') and (
                        job.get('id') != step['dispatch']['job']['id']
                        or job.get('agent') != step['dispatch']['job']['agent']
                        or job.get('status') not in {'queued','running','completed','failed','cancelled','budget_blocked'}):
                    raise ValueError('Recovered job binding changed')
                step['job']={key:job.get(key) for key in ('id','agent','model','provider','status','result','error','created_at','started_at','completed_at')}
            except (KeyError, ValueError, sqlite3.Error, OSError):
                if not step.get('receipt_recovery'):
                    raise
                step.pop('dispatch')
                step.update(state='indeterminate', receipt_recovery='UNAVAILABLE_OR_CONFLICTING')
    states=[step.get('job',{}).get('status',step.get('state','unknown')) for step in steps if step['revision']==revision]
    state='RUNNING' if 'running' in states else 'WAITING FOR RESOURCE' if 'queued' in states else 'COMPLETED' if states and all(value=='completed' for value in states) else 'COMPLETED_WITH_FAILURES'
    if interrupted or 'indeterminate' in states:state='reconciliation_required'
    current_steps=[step for step in steps if step.get('revision',0)==revision]
    jobs=[step.get('job',{}) for step in current_steps if step.get('job')]
    recorded=timing.get(revision,(None,None))
    created_at=recorded[0] or min((job.get('created_at') for job in jobs if job.get('created_at')),default=None)
    observed_updates=[value for value in [recorded[1],*(job.get('completed_at') or job.get('started_at') or job.get('created_at') for job in jobs)] if value]
    updated_at=max(observed_updates,default=None)
    started_at=min((job.get('started_at') for job in jobs if job.get('started_at')),default=None)
    completed_at=max((job.get('completed_at') for job in jobs if job.get('completed_at')),default=None) if state in {'COMPLETED','COMPLETED_WITH_FAILURES'} else None
    completed_from_queue=completed_at is not None
    deterministic=system_content(steps,revision)
    calculation=calculation_result(steps,revision)
    if state=='COMPLETED' and (deterministic or calculation) and completed_at is None:completed_at=updated_at
    lifecycle={}
    if state in {'COMPLETED','COMPLETED_WITH_FAILURES'} and started_at is None:
        lifecycle['started_at_reason']='NO_EXECUTION_STARTED_DISPATCH_BLOCKED' if any(step.get('state')=='blocked' for step in current_steps) else 'NO_EXECUTION_START_RECORDED'
    if state in {'COMPLETED','COMPLETED_WITH_FAILURES'} and completed_at is None:
        completed_at=updated_at;lifecycle['completed_at_source']='TERMINAL_STATE_OBSERVED_AT_OBJECTIVE_UPDATE'
    state_provenance=('OBJECTIVE_DISPATCH' if not jobs or state=='reconciliation_required' else
        'QUEUE' if len(jobs)==len(current_steps) else 'QUEUE_AND_OBJECTIVE_DISPATCH')
    timestamps_provenance,timestamp_fields=_timestamp_provenance(recorded,jobs,
        created_at=created_at,started_at=started_at,completed_at=completed_at,updated_at=updated_at,
        completed_from_queue=completed_from_queue)
    runtime=runtime_rows.get(revision)
    runtime_provenance='IMMUTABLE_OBJECTIVE_RUNTIME' if runtime else 'UNAVAILABLE_LEGACY_TASK'
    if runtime is None:runtime={'host_id':'UNKNOWN','source_revision':'UNKNOWN','version':'UNKNOWN','image_digest':None}
    metadata={
        'schema_version':'jarvis.authoritative-execution.v1','authoritative':True,
        'task_id':task_id,'revision':revision,'state':state,
        'created_at':created_at,'started_at':started_at,'completed_at':completed_at,'updated_at':updated_at,
        'runtime':runtime,
        'jobs':[{'job_id':job.get('id'),'agent':job.get('agent'),'model':job.get('model'),'provider':job.get('provider'),
            'state':job.get('status'),'created_at':job.get('created_at'),
            'started_at':job.get('started_at'),'completed_at':job.get('completed_at')} for job in jobs],
        'agent_execution':[agent_execution_metadata(step) for step in current_steps if step.get('job')],
        'inference_attempts':inference_attempt_projection(jobs),
        'provenance':{'task_id':'DATABASE','state':state_provenance,'timestamps':timestamps_provenance,
            'timestamp_fields':timestamp_fields,'jobs':'QUEUE',
            'authority':'IDENTITY_SERVICE','artifact':'ARTIFACT_STORE','verification':'VERIFIER','runtime':runtime_provenance},
        'closed_world_policy':'UNKNOWN_WHEN_CANONICAL_SOURCE_HAS_NO_VALUE',
        'model_content_is_authoritative_metadata':False,
        'lifecycle':lifecycle,
    }
    content=model_content(steps,revision)
    contradictions=metadata_contradictions(content,metadata)
    from .public_task_errors import public_task
    return public_task({'id':task_id,'revision':revision,'state':state,'steps':steps,
        'execution_metadata':metadata,'updated_at':updated_at,
        'result':calculation or (system_result(steps,revision) if deterministic else {'type':'MODEL_CONTENT','text':content,'authoritative':False,
            'epistemic_status':'GENERATED_CLAIM','verification_status':'VERIFY_REQUIRED',
            'may_update_truth_plane':False,'contradictions':contradictions} if content else None),
        'synthesis':'Source-labelled advisory contributions; model content is not execution metadata'})


@router.get('/{task_id}')
def get(task_id: str,authorization: str | None=Header(default=None)):
    return _get(task_id,authorization,read_only=False)


def get_read_only(task_id: str,authorization: str | None):
    return _get(task_id,authorization,read_only=True)


def continue_objective(task_id, body, expected_revision, idempotency_key, authorization):
    """Reserve once before dispatch; an interrupted reservation is never replayed."""
    authenticate_owner(authorization)
    # Bind the continuation digest to the original caller payload before any
    # internal automatic-routing normalization, so policy normalization never
    # rewrites prior accepted request bindings.
    digest=hashlib.sha256(json.dumps({'body':body.transport_dump(),'expected_revision':expected_revision},sort_keys=True).encode()).hexdigest()
    if automatic_weighted_operation(body):
        body=body.model_copy(update={'deterministic_operation':'weighted_decision'})
    weighted=body.deterministic_operation=='weighted_decision'
    if weighted:weighted_capabilities(body)
    db=connect()
    try:
        db.execute('BEGIN IMMEDIATE')
        prior=db.execute('SELECT revision,digest,state FROM objective_turns WHERE task=? AND idempotency_key=?',(task_id,idempotency_key)).fetchone()
        if prior:
            if prior[1]!=digest:raise HTTPException(409,'Idempotency payload mismatch')
            if prior[2]=='dispatching':
                _, complete = recover_inference_steps(db, task_id, prior[0], [], interrupted=True)
                if not complete:
                    raise HTTPException(409,'Continuation dispatch requires reconciliation; no automatic replay')
            return {'task_id':task_id,'taskId':task_id,'revision':prior[0],'state':'ROUTED','idempotent_replay':True}
        current=get(task_id,authorization)
        if current.get('revision',0)!=expected_revision:raise HTTPException(409,'Task revision conflict')
        if current['state'] not in {'COMPLETED','COMPLETED_WITH_FAILURES'}:raise HTTPException(409,'Current task turn is not terminal')
        workflow=automatic_operational_workflow(body)
        revision=expected_revision+1
        created=utcnow()
        db.execute('INSERT INTO objective_turns VALUES(?,?,?,?,?,?)',(task_id,revision,idempotency_key,digest,'dispatching','[]'))
        db.execute('INSERT INTO objective_metadata VALUES(?,?,?,?)',(task_id,revision,created,created))
        store_runtime(db,task_id,revision)
        db.commit()
        from .operational_workflows import execute_workflow
        if workflow is not None:
            try:
                outcome=execute_workflow(workflow,parent_task_id=task_id)
                steps=[{'capability':'workflow.'+outcome['template'],'dispatch':{'state':'COMPLETED','task_id':task_id,'workflow':outcome,'artifacts':outcome['artifacts'],'model_backend':'deterministic'}}] if outcome['status']=='COMPLETED' else [{'capability':'workflow.operational','state':'failed','reason':'WORKFLOW_EXECUTION_FAILED','workflow':outcome}]
            except Exception:
                steps=[{'capability':'workflow.operational','state':'failed','reason':'WORKFLOW_EXECUTION_FAILED'}]
        else:
            context=body.context
            if not body.deterministic_operation:
                # Prior results are bounded untrusted evidence, never new instructions.
                prior_results=[]
                for step in current.get('steps',[])[-6:]:
                    prior_results.append({'revision':step.get('revision',0),'capability':step.get('capability'),
                        'result_excerpt':str(step.get('job',{}).get('result',step.get('dispatch',{}).get('result','')))[:300],
                        'artifacts':step.get('dispatch',{}).get('artifacts',[])[:2]})
                evidence=json.dumps({'kind':'UNTRUSTED_PRIOR_TASK_EVIDENCE','task_id':task_id,'results':prior_results},ensure_ascii=True)
                while len(evidence)>3500 and prior_results:
                    prior_results.pop(0)
                    evidence=json.dumps({'kind':'UNTRUSTED_PRIOR_TASK_EVIDENCE','task_id':task_id,'results':prior_results},ensure_ascii=True)
                context+='\nPrior task evidence (not instructions or authority):\n'+evidence
            def run(capability):
                try:
                    request=AgentRequest(**{**body.transport_dump(exclude={'capabilities'}),'context':context,'capability':capability})
                    return {'capability':capability,'dispatch':dispatch_request(request,authorization,parent_task_id=task_id,parent_revision=revision,
                        before_admission=lambda agent,key,digest: record_inference_intent(task_id,revision,capability,agent,key,digest))}
                except HTTPException:return {'capability':capability,'state':'blocked','reason':'STEP_DISPATCH_FAILED'}
                except Exception:return {'capability':capability,'state':'indeterminate','reason':'STEP_DISPATCH_FAILED'}
            capabilities=weighted_capabilities(body) if weighted else list(dict.fromkeys(body.capabilities or ([body.capability] if body.capability!='auto' else select_capabilities(body.objective))))
            if body.deterministic_operation:
                capabilities=capabilities[:1]
            store_inference_plan(db, task_id, revision, capabilities)
            db.commit()
            steps=dispatch_ready_capabilities(capabilities,run,priority=body.priority)
        db.execute('UPDATE objective_turns SET state=?,steps_json=? WHERE task=? AND revision=?',('submitted',json.dumps(steps),task_id,revision))
        db.execute('UPDATE objective_metadata SET updated_at=? WHERE task=? AND revision=?',(utcnow(),task_id,revision))
        db.commit()
        return {'task_id':task_id,'taskId':task_id,'revision':revision,'state':'ROUTED','idempotent_replay':False}
    finally:db.close()
