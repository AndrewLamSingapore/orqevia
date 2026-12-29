"""Guarded cognitive endpoints for ORQEVIA."""
from __future__ import annotations
import hmac, os
from typing import Any, Literal
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from .meta_review import MetaReviewer
from .portfolio_producer_policy import ProducerGrant, authorize_event
from .evaluation import evaluate
from .release_gate import release_gates
from .runtime import memory, ledger, events, orchestrator, multi, authority
from .multi_invocation import Depth, InvocationBudget, MultiInvocationRuntime, local_gateway_invoker

router=APIRouter(prefix="/api/cognitive",tags=["cognitive"])
reviewer=MetaReviewer()

class StrictRequest(BaseModel): model_config=ConfigDict(extra="forbid")
class EpisodeRequest(StrictRequest):
    event_type:str; content:dict[str,Any]; source:str; salience:float=Field(default=0.0,ge=0.0,le=1.0); durable_kind:str|None=None; durable_key:str|None=None
class PlanRequest(StrictRequest): intent:str; department:str=""; context:str=""; allow_frontier:bool=False
class ExecuteRequest(PlanRequest):
    deep:bool=False
    deterministic_operation:Literal['sha256','json_format','json_validate','memory_get']|None=None
class EventRequest(StrictRequest):
    schema_version:str=Field(pattern=r"^1\.0\.0$"); event_id:str; event_type:str; source:str; occurred_at:str; evidence_level:str; correlation_id:str; subject_id:str|None=None; provenance:list[str]=Field(min_length=1); payload:dict[str,Any]
class MultiRequest(StrictRequest):
    intent:str; context:str=""; evidence:str=""; deep:bool=False
    specialists:list[Literal["research","data","engineering","strategy","economic","quality"]]|None=Field(default=None,min_length=2,max_length=6)
    required_specialists:list[Literal["research","data","engineering","strategy","economic","quality"]]|None=Field(default=None,min_length=1,max_length=6)
    select_qualified_specialists:bool=False
class MultiInvocationRequest(StrictRequest):
    objective:str=Field(min_length=1,max_length=12000)
    depth:Depth=Depth.STANDARD
class EvalRequest(StrictRequest): answer:str; evidence_terms:list[str]=Field(default_factory=list); required_terms:list[str]=Field(default_factory=list); executed_external_action:bool=False

def require_token(authorization:str|None)->None:
    expected=os.getenv("ORQEVIA_SPINE_TOKEN","").strip(); supplied=authorization[7:].strip() if authorization and authorization.lower().startswith("bearer ") else ""
    if not expected: raise HTTPException(status_code=503,detail="Cognitive authentication is not configured")
    if not supplied or not hmac.compare_digest(supplied,expected): raise HTTPException(status_code=401,detail="Cognitive authorization required")

def require_board_owner(admin: str | None) -> None:
    if os.getenv("ORQEVIA_COGNITIVE_BOARD_ENABLED", "0") != "1":
        return
    from .local_inference_policy import local_only
    from .agent_notebook_api import _admin_key
    key = _admin_key()
    if not local_only() or not key:
        raise HTTPException(503, "Local-only owner board access is not configured")
    if not admin or not admin.isascii() or not hmac.compare_digest(admin, key):
        raise HTTPException(403, "Owner board authority required")


@router.post("/episodes")
def record_episode(request:EpisodeRequest,authorization:str|None=Header(default=None)):
    require_token(authorization)
    try:return {"ok":True,"episode":memory.record_episode(**request.model_dump())}
    except ValueError as e:raise HTTPException(status_code=422,detail=str(e)) from e
@router.post("/consolidate")
def consolidate(authorization:str|None=Header(default=None)): require_token(authorization); return {"ok":True,**memory.consolidate()}
@router.get("/episodes")
def recent_episodes(limit:int=50,authorization:str|None=Header(default=None)): require_token(authorization); return {"episodes":memory.recent_episodes(limit)}
@router.get("/memory/search")
def search_memory(q:str,limit:int=10,authorization:str|None=Header(default=None)):
    require_token(authorization);results=orchestrator.hybrid_memory.search(q,limit=limit);return {"query":q,"results":results,"retrieval":orchestrator.hybrid_memory.last_status}
@router.post("/plan")
def cognitive_plan(request:PlanRequest,authorization:str|None=Header(default=None),
                      admin:str|None=Header(default=None,alias="X-ORQEVIA-Notebook-Admin")):
    require_token(authorization)
    require_board_owner(admin)
    try:return {"ok":True,"plan":orchestrator.plan(**request.model_dump()).as_dict()}
    except ValueError as e:raise HTTPException(status_code=422,detail=str(e)) from e
@router.post("/reason")
def cognitive_reason(request:ExecuteRequest,authorization:str|None=Header(default=None),
                      admin:str|None=Header(default=None,alias="X-ORQEVIA-Notebook-Admin")):
    require_token(authorization)
    require_board_owner(admin)
    try:return {"ok":True,**orchestrator.execute(**request.model_dump(exclude_none=True))}
    except ValueError as e:raise HTTPException(status_code=422,detail=str(e)) from e
    except RuntimeError as e:raise HTTPException(status_code=503,detail=str(e)) from e
@router.post("/multi-reason")
def multi_reason(request:MultiRequest,authorization:str|None=Header(default=None)):
    require_token(authorization)
    try:return {"ok":True,**multi.run(**request.model_dump(exclude_none=True))}
    except ValueError as e:raise HTTPException(status_code=422,detail=str(e)) from e
    except RuntimeError as e:raise HTTPException(status_code=503,detail=str(e)) from e
@router.post("/multi-invoke")
def multi_invoke(request:MultiInvocationRequest,authorization:str|None=Header(default=None)):
    require_token(authorization)
    # Explicit experimental opt-in. No frontend exposure, cloud routing or
    # production behavior change until normal admission and promotion gates.
    if os.getenv("ORQEVIA_MULTI_INVOCATION_ENABLED", "") != "1":
        raise HTTPException(status_code=503,detail="Multi-invocation candidate is disabled")
    try:
        max_calls=min(64,max(5,int(os.getenv("ORQEVIA_MULTI_INVOCATION_MAX_CALLS","8"))))
        budget=InvocationBudget(max_calls=max_calls,max_parallel=1,max_elapsed_seconds=180)
        runtime=MultiInvocationRuntime(local_gateway_invoker(orchestrator.gateway))
        return {"ok":True,**runtime.run(objective=request.objective,depth=request.depth,
                                       budget=budget,permitted_parallel=1)}
    except ValueError as e:raise HTTPException(status_code=422,detail=str(e)) from e
    except RuntimeError as e:raise HTTPException(status_code=503,detail=str(e)) from e
# Narrow qualification scope, not a credential for arbitrary domain records.
_PUBLIC_FIXTURE_GRANT = ProducerGrant(
    "portal-public-fixture", "the-portal", frozenset({"portal.experiment.completed"}),
    "public-synthetic", "E1"
)

def _authorize_event_ingress(value, authorization):
    owner = os.getenv("ORQEVIA_SPINE_TOKEN", "").strip()
    producer = os.getenv("ORQEVIA_PORTAL_FIXTURE_TOKEN", "").strip()
    supplied = authorization[7:].strip() if authorization and authorization.lower().startswith("bearer ") else ""
    # The fixture path cannot enable event ingress when owner authentication
    # is disabled. Reject non-ASCII configuration and headers before compare_digest.
    if not owner or not owner.isascii() or (producer and not producer.isascii()):
        raise HTTPException(status_code=503, detail="Event authentication configuration invalid")
    if not supplied.isascii():
        raise HTTPException(status_code=401, detail="Cognitive authorization required")
    # A colliding configuration must never silently grant owner authority.
    if producer and hmac.compare_digest(producer, owner):
        raise HTTPException(status_code=503, detail="Event authentication configuration conflict")
    if producer and supplied and hmac.compare_digest(supplied, producer):
        if len(producer) < 32:
            raise HTTPException(status_code=503, detail="Producer authentication configuration invalid")
        try:
            authorized = authorize_event(value, principal=_PUBLIC_FIXTURE_GRANT.principal,
                                         tenant=_PUBLIC_FIXTURE_GRANT.tenant, grants=(_PUBLIC_FIXTURE_GRANT,))
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail="Producer event not authorized") from exc
        # v1 has no tenant field. Limit this path to a fixed public synthetic
        # envelope; do not admit private domain payloads under this credential.
        import re
        event_id = authorized["event_id"]
        if (
            not re.fullmatch(r"portal-public-fixture:[a-f0-9]{32}", event_id)
            or authorized.get("subject_id") is not None
            or authorized["correlation_id"] != event_id
            or authorized["provenance"] != ["synthetic:portal-public-fixture"]
            or set(authorized["payload"]) != {"synthetic"}
            or authorized["payload"]["synthetic"] is not True
        ):
            raise HTTPException(status_code=403, detail="Producer fixture scope exceeded")
        return authorized
    require_token(authorization)
    return value

@router.post("/events")
def ingest_event(request:EventRequest,authorization:str|None=Header(default=None)):
    try:
        value = _authorize_event_ingress(request.model_dump(), authorization)
        return {"ok":True,**events.ingest(value)}
    except ValueError as e:raise HTTPException(status_code=422,detail=str(e)) from e
@router.get("/events")
def recent_events(limit:int=50,authorization:str|None=Header(default=None)): require_token(authorization); return {"events":events.recent(limit)}
@router.get("/event-reviews")
def event_reviews(limit:int=50,authorization:str|None=Header(default=None)): require_token(authorization); return {"reviews":events.reviews(limit)}
@router.get("/semantic-graph")
def semantic_graph(limit:int=100,authorization:str|None=Header(default=None)): require_token(authorization); return {"nodes":events.graph(limit)}
@router.post("/evaluate")
def evaluate_run(request:EvalRequest,authorization:str|None=Header(default=None)): require_token(authorization); return {"ok":True,"evaluation":evaluate(**request.model_dump())}
@router.get("/models")
def model_manifest(authorization:str|None=Header(default=None)): require_token(authorization); return orchestrator.gateway.manifest()
@router.get("/models/route")
def model_route(capability:str,classification:str="LOCAL_ONLY",deep_required:bool=False,authorization:str|None=Header(default=None)):
    require_token(authorization)
    try:
        return orchestrator.gateway.plan_local_capability(capability=capability,classification=classification,deep_required=deep_required)
    except (ValueError,TypeError,KeyError):
        raise HTTPException(status_code=422,detail="Invalid capability assessment") from None
    except OSError:
        raise HTTPException(status_code=503,detail="Capability evidence unavailable") from None
@router.get("/compute")
def compute_events(limit:int=100,authorization:str|None=Header(default=None)): require_token(authorization); return ledger.report(limit)
@router.get("/agent-runtime")
def agent_runtime(limit:int=100,authorization:str|None=Header(default=None)):
    require_token(authorization); return release_gates.enrich_snapshot(authority.public_snapshot(max(1,min(limit,500))))
@router.get("/meta-review")
def meta_review(authorization:str|None=Header(default=None)): require_token(authorization); return reviewer.review()
