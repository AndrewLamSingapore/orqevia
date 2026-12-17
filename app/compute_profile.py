"""Optional measured machine envelope, independent of Registry and TAP."""
from functools import lru_cache
import hashlib,json,logging,os,re
from pathlib import Path


@lru_cache(maxsize=1)
def load_compute_profile():
    filename=os.getenv('ORQEVIA_MEASURED_COMPUTE_PROFILE','').strip()
    if not filename:return None
    expected=os.getenv('ORQEVIA_MEASURED_COMPUTE_PROFILE_SHA256','').lower()
    raw=Path(filename).read_bytes()
    if not expected or hashlib.sha256(raw).hexdigest()!=expected:
        raise RuntimeError('Measured Compute Profile integrity mismatch')
    profile=json.loads(raw)
    if not isinstance(profile,dict) or profile.get('schema')!='abex.measured-compute.v1':
        raise RuntimeError('Unsupported measured Compute Profile schema')
    bounds=('normal_concurrency','minimum_available_mib','context_tokens','output_limit')
    if any(type(profile.get(key)) is not int or profile[key]<1 for key in bounds):
        raise RuntimeError('Invalid measured Compute Profile bounds')
    models=profile.get('models')
    if (not isinstance(models,dict) or not models or
            any(not isinstance(name,str) or not name or not isinstance(details,dict)
                for name,details in models.items())):
        raise RuntimeError('Invalid measured Compute Profile models')
    if not isinstance(profile.get('generation_options',{}),dict):
        raise RuntimeError('Invalid measured Compute Profile generation options')
    if (not isinstance(profile.get('runtime_version'),str) or
            not profile['runtime_version'].strip() or
            any(not isinstance(details.get('digest'),str) or
                re.fullmatch(r'[0-9a-fA-F]{64}', details['digest']) is None
                for details in models.values())):
        raise RuntimeError('Invalid measured Compute Profile runtime identity')
    return profile


@lru_cache(maxsize=1)
def runtime_compute_profile():
    """Treat a malformed optional envelope as absent, retaining baseline N=1.

    The strict loader remains available to diagnostics/tests. Runtime callers
    must not make ORQEVIA unavailable because an optional profile is malformed.
    """
    try:
        return load_compute_profile()
    except (OSError, RuntimeError, ValueError, TypeError, KeyError):
        logging.getLogger(__name__).warning(
            'Invalid measured Compute Profile; using baseline inference policy'
        )
        return None


MAX_IDENTITY_RESPONSE_BYTES = 131072


def _read_runtime_identity_object(endpoint, path, *, timeout):
    """Read a complete bounded identity response, never a truncated valid prefix."""
    import urllib.request
    from .deterministic_ops import parse_strict_json

    with urllib.request.urlopen(endpoint.rstrip('/') + path, timeout=timeout) as response:
        raw = response.read(MAX_IDENTITY_RESPONSE_BYTES + 1)
    if len(raw) > MAX_IDENTITY_RESPONSE_BYTES:
        raise ValueError('Runtime identity response exceeds byte budget')
    value = parse_strict_json(raw)
    if not isinstance(value, dict):
        raise ValueError('Runtime identity response must be an object')
    return value


def verify_runtime_identity(profile, endpoint, *, timeout=10):
    """Bind a measured admission to the live Ollama version and model bytes."""
    try:
        version = _read_runtime_identity_object(endpoint, '/api/version', timeout=timeout)['version']
        if version != profile['runtime_version']:
            raise RuntimeError('Model runtime differs from measured envelope')
        models = _read_runtime_identity_object(endpoint, '/api/tags', timeout=timeout)['models']
        if not isinstance(models,list):
            raise ValueError('Invalid installed model inventory')
        installed={}
        for model in models:
            name,digest=model['name'],model['digest']
            if (not isinstance(name,str) or not name or name in installed or
                    not isinstance(digest,str) or re.fullmatch(r'[0-9a-fA-F]{64}',digest) is None):
                raise ValueError('Invalid or ambiguous installed model identity')
            installed[name]=digest
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        raise RuntimeError('Model runtime identity unavailable') from exc
    if any(installed.get(name)!=details['digest'] for name,details in profile['models'].items()):
        raise RuntimeError('Model digest differs from measured envelope')


def validate_configuration(settings,queue_policy):
    profile=runtime_compute_profile()
    if not profile:return
    if queue_policy.global_concurrency>profile['normal_concurrency']:
        raise RuntimeError('Queue concurrency exceeds measured envelope')
    if settings.multi_specialist_workers>profile['normal_concurrency']:
        raise RuntimeError('Specialist concurrency exceeds measured envelope')
    if settings.context_tokens>profile['context_tokens'] or settings.max_output_tokens>profile['output_limit']:
        raise RuntimeError('Configured inference context/output exceeds measured envelope')
    if not set(settings.required_models).issubset(profile['models']):
        raise RuntimeError('Configured model is outside measured envelope')
    verify_runtime_identity(profile,settings.ollama_base_url)


def generation_options():
    profile=runtime_compute_profile()
    return dict(profile.get('generation_options',{})) if profile else {}


def require_compute_capacity(model, endpoint=None, *, already_admitted=False, context_tokens=None, output_tokens=None):
    """Validate the model; apply RAM admission only without an owned reservation.

    The trusted HOME_ECO executor may reuse its active ResourceGuardian
    reservation. RAM consumed by that admitted model is not a cancellation.
    """
    profile=runtime_compute_profile()
    if not profile:return
    if model not in profile['models']:
        raise PermissionError('Model is outside measured Compute Profile')
    for value,key in ((context_tokens,'context_tokens'),(output_tokens,'output_limit')):
        if value is not None and (type(value) is not int or not 0<value<=profile[key]):
            raise PermissionError('Request token envelope exceeds measured Compute Profile')
    if already_admitted is True:
        return
    if profile:
        try:require_bounded_work_capacity()
        except PermissionError:
            raise PermissionError('Measured Compute Profile memory reserve reached; local inference held') from None
    if endpoint is not None:
        verify_runtime_identity(profile,endpoint,timeout=1)


def require_bounded_work_capacity():
    """Admit bounded local work by RAM reserve, independent of model slots.

    The WebAssembly executor has its own fuel, memory, and concurrency limits;
    a measured model's presence is irrelevant to that non-inference work.
    """
    profile=runtime_compute_profile()
    if not profile:return
    import psutil
    if psutil.virtual_memory().available < profile['minimum_available_mib']*1048576:
        raise PermissionError('Measured Compute Profile memory reserve reached; bounded work held')
