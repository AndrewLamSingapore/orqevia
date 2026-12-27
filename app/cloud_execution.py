"""Execute catalog-selected reasoning through the existing queue and action ledger."""
from copy import deepcopy
from .compute_catalog import load_catalog, PINNED_TEXT_ADAPTERS, SCOPED_SECRET_KINDS
from .provider_runtime import ChatCompletionProvider, HuggingFaceProvider, ProviderFailure
from .secret_refs import resolve_secret
from .hf_admission import require_hf_admission,require_hf_fallback_policy
from .provider_circuit import ProviderCircuits

PROVIDER_CIRCUITS=ProviderCircuits()


def _dispatch_binding(entry):
    """Bind prepared disclosure, consent and caps; not changing observations."""
    fields=('id','provider_kind','location','tier','model','endpoint','secret_ref',
        'enabled','qualification_status','context_tokens','output_tokens',
        'task_budgets','allowed_task_classes','allowed_prompt_bindings',
        'fallback_ids','hf_fallback_policy','max_retries','capabilities',
        'capability_evidence')
    return deepcopy({field:entry.get(field) for field in fields})


def adapter_for(entry):
    """Build only a retired identity adapter, rejecting cross-provider secrets."""
    kind=entry.get('provider_kind','chat_completions')
    if not isinstance(kind,str):
        raise ProviderFailure('PROVIDER_UNQUALIFIED',pre_execution=True)
    ref=entry.get('secret_ref')
    scoped_kind=SCOPED_SECRET_KINDS.get(ref) if isinstance(ref,str) else None
    scope_codes={'huggingface':'HF', 'qwen_china_chat':'QWEN', 'kimi_china_chat':'KIMI',
                 'glm_china_chat':'GLM', 'openai_responses':'OPENAI', 'deepseek_chat':'DEEPSEEK'}
    if scoped_kind is not None and kind!=scoped_kind:
        raise ProviderFailure(scope_codes[scoped_kind]+'_CREDENTIAL_SCOPE_DENIED',pre_execution=True)
    adapter=PINNED_TEXT_ADAPTERS.get(kind)
    if adapter is not None:
        if kind in ('qwen_china_chat','kimi_china_chat','glm_china_chat') and entry.get('endpoint')!=adapter.ENDPOINT:
            raise ProviderFailure(scope_codes[kind]+'_ENDPOINT_SCOPE_DENIED',pre_execution=True)
        return adapter(ref,secret_resolver=resolve_secret)
    if kind=='huggingface':
        return HuggingFaceProvider(ref,secret_resolver=resolve_secret)
    if kind!='chat_completions':
        raise ProviderFailure('PROVIDER_UNQUALIFIED',pre_execution=True)
    return ChatCompletionProvider(entry['endpoint'],ref,secret_resolver=resolve_secret)


def require_text_admission(entry,job):
    if entry.get('provider_kind') in PINNED_TEXT_ADAPTERS and (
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
