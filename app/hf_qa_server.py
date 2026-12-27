"""Retired paid HF question-answering execution entrypoints."""

from .client_auth import authenticate_owner
from .provider_runtime import ProviderFailure


def execute_governed_router_qa(*, authorization, queue, data, available_providers,
        provider_id, agent_id, task_id, context, question, data_classification,
        max_cost_usd, timeout_seconds=30, primary_timeout_seconds=15):
    authenticate_owner(authorization)
    raise ProviderFailure('EXTERNAL_PROVIDER_EXECUTION_RETIRED', pre_execution=True)


def execute_governed_qa(*, authorization, **request):
    authenticate_owner(authorization)
    raise ProviderFailure('EXTERNAL_PROVIDER_EXECUTION_RETIRED', pre_execution=True)
