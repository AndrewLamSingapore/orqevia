import pytest
from app.tier_router import Backend, Tier, select_route, required_tier

BACKENDS=(Backend('cpu','gemma3:1b',Tier.NANO,'local'),
          Backend('provider-neutral','simulated-mini',Tier.MINI,'cloud'))


def test_requirement_does_not_shrink_to_fit_local_capacity():
    assert required_tier('Reply OK')==Tier.NANO
    assert required_tier('Refactor this multi-file implementation')==Tier.MINI
    assert required_tier('Produce a formal proof for this cryptographic protocol')==Tier.FLAGSHIP
    assert required_tier('Summarize','x'*16001)==Tier.FLAGSHIP


def route(**kwargs):
    arguments=dict(minimum_tier=Tier.NANO,classification='CLOUD_PERMITTED',text='Public arithmetic question')
    arguments.update(kwargs)
    return select_route(BACKENDS,**arguments)


def test_smallest_sufficient_local_tier_and_queue_limit():
    assert route().backend.name == 'cpu'
    assert route(local_saturated=True).state == 'QUEUED'
    assert route(minimum_tier=Tier.MINI).state == 'UNAVAILABLE'
    assert route().grants_execution_authority is False


@pytest.mark.parametrize('classification',['LOCAL_ONLY','SENSITIVE','RESTRICTED','unknown'])
def test_restricted_data_never_routes_externally(classification):
    result=route(classification=classification,local_saturated=True,provider_authorized=True,
                 disclosure_authorized=True,cost_authorized=True)
    assert result.backend is None or result.backend.location != 'cloud'


@pytest.mark.parametrize('missing',['provider_authorized','disclosure_authorized','cost_authorized'])
def test_independent_cloud_authorizations_are_all_required(missing):
    args=dict(local_saturated=True,provider_authorized=True,disclosure_authorized=True,cost_authorized=True)
    args[missing]=False
    assert route(**args).state == 'QUEUED'


def test_simulated_cloud_eligibility_is_not_authority_and_failure_is_local():
    args=dict(local_saturated=True,provider_authorized=True,disclosure_authorized=True,cost_authorized=True)
    result=route(**args)
    assert result.backend.location == 'cloud' and not result.grants_execution_authority
    assert route(text='api_key=do-not-disclose',**args).state == 'QUEUED'
    assert select_route((BACKENDS[0],),minimum_tier=Tier.NANO,classification='CLOUD_PERMITTED',text='public',**args).state == 'QUEUED'
    assert route(minimum_tier=Tier.FLAGSHIP,**args).state == 'UNAVAILABLE'


@pytest.mark.parametrize('saturated', [False, True])
@pytest.mark.parametrize('classification', ['LOCAL_ONLY', 'CLOUD_PERMITTED', 'SENSITIVE', 'RESTRICTED'])
@pytest.mark.parametrize('secret', [False, True])
def test_minimum_selection_preserves_ties_and_data_residency(saturated, classification, secret):
    from app.tier_router import select_direct_route
    local = Backend('same', 'first', Tier.MINI, 'local')
    tied = Backend('same', 'second', Tier.MINI, 'local')
    remote = Backend('remote', 'cloud', Tier.NANO, 'cloud')
    candidates = (Backend('a', 'off', Tier.NANO, 'local', False),
                  Backend('a', 'deep', Tier.FLAGSHIP, 'local'), local, remote, tied)
    text = 'password=private' if secret else 'public'
    options = dict(minimum_tier=Tier.NANO, classification=classification,
                   text=text, local_saturated=saturated)
    for selected in (select_direct_route(candidates, **options),
                     select_route(candidates, **options, provider_authorized=True,
                                  disclosure_authorized=True, cost_authorized=True)):
        external = saturated and classification == 'CLOUD_PERMITTED' and not secret
        assert selected.backend is (remote if external else local)
        assert selected.state == ('QUEUED' if saturated and not external else 'READY')
        assert not selected.grants_execution_authority


@pytest.mark.parametrize('flag', ['local_saturated', 'provider_authorized',
                                  'disclosure_authorized', 'cost_authorized'])
@pytest.mark.parametrize('value', ['false', 'true', 1, 0, None, [], {}])
def test_route_denies_non_boolean_availability_or_authorization(flag, value):
    options = dict(local_saturated=True, provider_authorized=True,
                   disclosure_authorized=True, cost_authorized=True)
    options[flag] = value
    result = route(**options)
    assert result.state == 'DENIED' and result.backend is None
    assert not result.grants_execution_authority


@pytest.mark.parametrize('backend', [
    Backend('a', 'bad', Tier.NANO, 'local', 'false'),
    Backend('a', 'bad', Tier.NANO, 'local', 1),
    Backend('a', 'bad', 0, 'local'),
    Backend('a', '', Tier.NANO, 'local'),
    Backend(' a ', 'bad', Tier.NANO, 'local'),
    None,
])
def test_malformed_backend_cannot_outrank_valid_backend(backend):
    from app.tier_router import select_direct_route
    good = Backend('z', 'valid', Tier.MINI, 'local')
    options = dict(minimum_tier=Tier.NANO, classification='LOCAL_ONLY', text='public')
    for selector in (select_route, select_direct_route):
        result = selector((backend, good), **options)
        assert result.backend is good and not result.grants_execution_authority
        assert selector((backend,), **options).state == 'UNAVAILABLE'


@pytest.mark.parametrize('kwargs', [{'local_saturated': 'false'}, {'classification': []}, {'text': None}])
def test_direct_route_rejects_invalid_metadata(kwargs):
    from app.tier_router import select_direct_route
    args = dict(minimum_tier=Tier.NANO, classification='CLOUD_PERMITTED', text='public')
    args.update(kwargs)
    result = select_direct_route(BACKENDS, **args)
    assert result.state == 'UNAVAILABLE' and result.backend is None


@pytest.mark.parametrize('enabled', ['false', 'true', 1, None, []])
def test_catalog_cannot_activate_untyped_provider(tmp_path, enabled):
    import json
    from app.compute_catalog import load_catalog, choose
    item = dict(id='candidate', model='fixture', tier='NANO', location='local',
                enabled=enabled, endpoint='http://127.0.0.1:11434', context_tokens=100, output_tokens=10)
    path = tmp_path / 'catalog.json'
    path.write_text(json.dumps({'models': [item]}), encoding='utf-8')
    with pytest.raises(ValueError, match='enabled flag'):
        load_catalog(path)
    assert choose([item], Tier.NANO, 'LOCAL_ONLY', 'public') == []


def test_catalog_rejects_duplicate_enabled_field_and_keeps_false_inactive(tmp_path):
    from app.compute_catalog import load_catalog, choose
    import json
    item = dict(id='candidate', model='fixture', tier='NANO', location='local',
                enabled=False, endpoint='http://127.0.0.1:11434', context_tokens=100, output_tokens=10)
    path = tmp_path / 'catalog.json'
    path.write_text(json.dumps({'models': [item]}), encoding='utf-8')
    assert choose(load_catalog(path), Tier.NANO, 'LOCAL_ONLY', 'public') == []
    path.write_text(path.read_text().replace('"enabled": false', '"enabled": false, "enabled": true'), encoding='utf-8')
    with pytest.raises(ValueError, match='Duplicate JSON key'):
        load_catalog(path)


@pytest.mark.parametrize('field,value', [
    ('output_tokens', True), ('output_tokens', 1.5), ('context_tokens', '100'),
    ('concurrency', True), ('concurrency', 1.5), ('concurrency', '2'),
    ('expected_seconds', True), ('expected_cost_usd', '0.01'),
    ('expected_seconds', 10**400), ('expected_cost_usd', 10**400),
])
def test_catalog_rejects_coerced_capacity_and_measurements(tmp_path, field, value):
    import json
    from app.compute_catalog import load_catalog
    item = dict(id='candidate', model='fixture', tier='NANO', location='local',
                enabled=True, endpoint='http://127.0.0.1:11434',
                context_tokens=100, output_tokens=10)
    item[field] = value
    path = tmp_path / 'catalog.json'
    path.write_text(json.dumps({'models': [item]}), encoding='utf-8')
    with pytest.raises(ValueError, match='Invalid'):
        load_catalog(path)
