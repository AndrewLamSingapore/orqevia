"""Execute catalog-selected reasoning through the existing queue and action ledger."""
from copy import deepcopy
from .compute_catalog import load_catalog
from .provider_runtime import ChatCompletionProvider, HuggingFaceProvider, ProviderFailure
from .secret_refs import resolve_secret
from .hf_admission import require_hf_admission,require_hf_fallback_policy
from .provider_circuit import ProviderCircuits
from .openai_deepseek_providers import OpenAIResponsesProvider,DeepSeekChatProvider
from .qwen_china_provider import QwenChinaChatProvider
from .kimi_china_provider import KimiChinaChatProvider
from .glm_china_provider import GLMChinaChatProvider

PROVIDER_CIRCUITS=ProviderCircuits()


def _dispatch_binding(entry):
    """Bind prepared disclosure, consent and caps; not changing observations."""
    fields=('id','provider_kind','location','tier','model','endpoint','secret_ref',
        'enabled','qualification_status','context_tokens','output_tokens',
        'input_usd_million','output_usd_million','cached_usd_million',
        'task_budgets','allowed_task_classes','allowed_prompt_bindings',
        'fallback_ids','hf_fallback_policy','max_retries','capabilities',
        'rate_evidence','capability_evidence')
    return deepcopy({field:entry.get(field) for field in fields})


def adapter_for(entry):
    if entry.get('provider_kind')=='openai_responses':
        return OpenAIResponsesProvider(entry['secret_ref'],secret_resolver=resolve_secret)
    if entry.get('provider_kind')=='deepseek_chat':
        return DeepSeekChatProvider(entry['secret_ref'],secret_resolver=resolve_secret)
    if entry.get('provider_kind')=='glm_china_chat':
        if entry.get('endpoint')!=GLMChinaChatProvider.ENDPOINT:
            raise ProviderFailure('GLM_ENDPOINT_SCOPE_DENIED',pre_execution=True)
        return GLMChinaChatProvider(entry['secret_ref'],secret_resolver=resolve_secret)
    if entry.get('secret_ref')==GLMChinaChatProvider.SECRET_REF:
        raise ProviderFailure('GLM_CREDENTIAL_SCOPE_DENIED',pre_execution=True)
    if entry.get('provider_kind')=='kimi_china_chat':
        if entry.get('endpoint')!=KimiChinaChatProvider.ENDPOINT:
            raise ProviderFailure('KIMI_ENDPOINT_SCOPE_DENIED',pre_execution=True)
        return KimiChinaChatProvider(entry['secret_ref'],secret_resolver=resolve_secret)
    if entry.get('secret_ref')==KimiChinaChatProvider.SECRET_REF:
        raise ProviderFailure('KIMI_CREDENTIAL_SCOPE_DENIED',pre_execution=True)
    if entry.get('provider_kind')=='qwen_china_chat':
        if entry.get('endpoint')!=QwenChinaChatProvider.ENDPOINT:
            raise ProviderFailure('QWEN_ENDPOINT_SCOPE_DENIED',pre_execution=True)
        return QwenChinaChatProvider(entry['secret_ref'],secret_resolver=resolve_secret)
    if entry.get('secret_ref')==QwenChinaChatProvider.SECRET_REF:
        raise ProviderFailure('QWEN_CREDENTIAL_SCOPE_DENIED',pre_execution=True)
    if entry.get('provider_kind')=='huggingface':
        return HuggingFaceProvider(entry['secret_ref'],secret_resolver=resolve_secret)
    # A HF credential must never reach an unrelated host, even if a malformed
    # catalog bypassed load_catalog or used the environment-reference variant.
    if entry.get('secret_ref') in {'env:HF_TOKEN','file:HF_TOKEN'}:
        raise ProviderFailure('HF_CREDENTIAL_SCOPE_DENIED',pre_execution=True)
    return ChatCompletionProvider(entry['endpoint'],entry['secret_ref'],secret_resolver=resolve_secret)


def require_text_admission(entry,job):
    if entry.get('provider_kind') in {'openai_responses','deepseek_chat','qwen_china_chat','kimi_china_chat','glm_china_chat'} and (
        job.get('response_format','text')!='text' or job.get('model_role')=='embedding'
    ):
        raise ProviderFailure('UNSUPPORTED_CAPABILITY',pre_execution=True)


def require_fallback_admission(primary,target,job):
    """Revalidate every alternate before credential resolution or disclosure."""
    if not target.get('enabled') or target.get('qualification_status')!='QUALIFIED':
        raise ProviderFailure('FALLBACK_UNQUALIFIED',pre_execution=True)
    if target.get('location')!='cloud':
        raise ProviderFailure('FALLBACK_POLICY_DENIED',pre_execution=True)
    require_text_admission(target,job)
    if primary.get('provider_kind')=='huggingface':
        require_hf_fallback_policy(primary,job,target)
        require_hf_admission(target,job,target['id'],primary=primary)
    else:
        # Preserve the prohibition on generic cloud -> implicit HF disclosure.
        require_hf_admission(target,job,target['id'])
    if target.get('provider_kind')!='huggingface' and target.get('secret_ref') in {'env:HF_TOKEN','file:HF_TOKEN'}:
        raise ProviderFailure('HF_CREDENTIAL_SCOPE_DENIED',pre_execution=True)


def configured_provider_health():
    """Readiness inventory, with no health inference or network side effects.

    Endpoint and credential reference/value are deliberately absent from reports.
    External activation and selection remain explicit configuration decisions.
    """
    result=[]
    for entry in load_catalog():
        if entry.get('location')!='cloud':continue
        result.append({'provider_id':entry['id'],'readiness':'POLICY_BLOCKED',
                       'provider_health':'UNMEASURED','network_probe_performed':False,
                       'circuit':PROVIDER_CIRCUITS.snapshot(entry['id'])})
    return result


def execute_cloud(job,provider,data,cancelled, *, include_identity=False, expected_entry=None):
    """Retired external executor. Cannot resolve credentials or disclose input."""
    raise ProviderFailure('EXTERNAL_PROVIDER_EXECUTION_RETIRED', pre_execution=True)
