"""Candidate entrypoint. Legacy authority endpoints are not mounted here."""
from contextlib import asynccontextmanager
from fastapi import FastAPI,Header
from .agent_dispatch_api import router as agents
from .agent_conditioning import install_direct_dispatch_conditioning
from .objective_api import router as objectives
from .artifact_delivery import router as artifacts
from .interface_node import router as interface
from .interface_contract import router as dell_interface
from .compute_queue_api import router as compute,start_compute_queue,stop_compute_queue
from .action_records import action_ledger,close_ledgers
from .client_auth import authenticate_owner
from .agent_registry import registered_agent_ids
from .agent_cert_event_api import router as certification_events
from .media_api import router as media
from .project_workflows import get_project_workflow_service, router as project_workflows
from .agent_notebook_api import router as agent_notebooks
from .model_registry_api import router as model_registry
from .debate_api import router as debates
from .academy_api import router as academy
from .observability import PRIVACY_FASTAPI_TELEMETRY

install_direct_dispatch_conditioning()


@asynccontextmanager
async def lifespan(app):
    from .portfolio_recovery_worker import start_recovery
    from .portfolio_relay import start_configured_relay

    recovery = relay = None
    try:
        start_compute_queue()
        get_project_workflow_service().recover_pending()
        recovery = start_recovery()
        relay = start_configured_relay()
        yield
    finally:
        try:
            try:
                if relay is not None:
                    relay.stop()
            finally:
                if recovery is not None:
                    recovery.stop()
        finally:
            try:
                stop_compute_queue()
            finally:
                close_ledgers()


app=FastAPI(title='ORQEVIA direct-execution candidate',lifespan=lifespan,telemetry=PRIVACY_FASTAPI_TELEMETRY)
for router in (agents,objectives,artifacts,interface,dell_interface,compute,certification_events,media,project_workflows,agent_notebooks,model_registry,debates,academy):app.include_router(router)


@app.get('/health')
def health(authorization: str | None=Header(None)):
    authenticate_owner(authorization)
    return {'state':'READY','execution_model':'DIRECT_OBSERVED',
        'agents':len(registered_agent_ids(include_orchestrator=False)),'logging':action_ledger().status()}


@app.post('/api/observability/flush')
def flush(authorization: str | None=Header(None)):
    authenticate_owner(authorization)
    ledger=action_ledger()
    return {'flushed':ledger.flush(),'logging':ledger.status()}
