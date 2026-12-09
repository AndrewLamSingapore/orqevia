import json
import pytest
from app import workspace_capabilities as work

def test_ideas_persist_without_executing_or_overwriting_other_records(tmp_path):
    assert work.ideas(tmp_path)['ideas']==[]
    first=work.ideas(tmp_path,{'title':'Investigate source provenance','body':'Preserve original records.'})
    second=work.ideas(tmp_path,{'title':'Follow up','body':'Review the first draft.'})
    assert len(second['ideas'])==2 and second['ideas'][0]==first['ideas'][0]
    assert all(i['state']=='DRAFT' for i in work.ideas(tmp_path)['ideas'])

def test_scaffolding_recovers_existing_generator_without_running_files(tmp_path):
    result=work.scaffold({'kind':'project','name':'Observed project','description':'Reviewable candidate only.'})
    assert result['files'] and result['execution_performed'] is False
    assert 'backend/app.py' in result['files'] and not list(tmp_path.iterdir())
    with pytest.raises(ValueError):work.scaffold({'kind':'arbitrary-shell','name':'x'})
    template=work.scaffold({'kind':'verification','name':'observed'})
    assert any('placeholder' in warning for warning in template['warnings'])

def test_workspace_status_does_not_invent_release_or_validation_success(tmp_path):
    status=work.workspace_status(tmp_path)
    assert status['release']['status']=='UNAVAILABLE'
    assert status['validation']['status']=='UNAVAILABLE'
    assert status['boundaries']['arbitrary_shell'] is False
    assert status['boundaries']['agent_registry_required'] is False


def test_inventory_construction_reuses_canonical_compiler_without_execution(tmp_path, monkeypatch):
    from app.scaffolding import ScaffoldingEngine

    spec = {
        'version': 1, 'template': 'inventory', 'title': 'Inventory', 'record': 'Item',
        'fields': [
            {'id': 'name', 'type': 'text', 'label': 'Name'},
            {'id': 'quantity', 'type': 'integer', 'label': 'Quantity'},
            {'id': 'minimum', 'type': 'integer', 'label': 'Minimum'},
        ],
    }
    monkeypatch.chdir(tmp_path)

    def unexpected(*args, **kwargs):
        raise AssertionError('Construction must not execute a subprocess')

    monkeypatch.setattr(work.subprocess, 'run', unexpected)
    request = {'kind': 'inventory_project', 'spec': spec}
    result = work.scaffold(request)
    expected = ScaffoldingEngine().inventory_project(spec)
    assert result['kind'] == expected.kind
    assert result['artifact_id'] == expected.artifact_id
    assert result['fingerprint'] == expected.fingerprint()
    assert result['files'] == expected.files
    assert result['execution_performed'] is False
    assert 'not been executed or deployed' in result['disclosure']
    assert json.loads(result['files']['config/app.json']) == spec
    for invalid in (
        {**request, 'path': 'outside'},
        {**request, 'command': 'run'},
        {**request, 'records': []},
        {'kind': 'inventory_project'},
        {**request, 'spec': {**spec, 'records': []}},
        {**request, 'spec': {**spec, 'version': True}},
        {**request, 'spec': {**spec, 'fields': [{'id': 'command', 'type': 'text', 'label': 'Command'}]}},
        {'kind': [], 'name': 'invalid'},
    ):
        with pytest.raises(ValueError):
            work.scaffold(invalid)
    assert not list(tmp_path.iterdir())
