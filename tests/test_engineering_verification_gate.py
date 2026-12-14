import hashlib

import pytest

from app.engineering_loop import build_verify


def valid_receipt(path):
    return {
        'passed':True,
        'verdict':'ACCEPT',
        'verifier':'a18',
        'independent':True,
        'candidate_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
        'checks':[{'name':'content','status':'PASS','evidence_ref':'fixture:executed'}],
    }


def test_evidence_bound_verifier_receipt_is_accepted(tmp_path,monkeypatch):
    monkeypatch.setenv('ORQEVIA_DATA_DIR',str(tmp_path/'data'))
    outcome=build_verify(root=tmp_path/'run',objective='fixture',builder=lambda *_:'candidate',
        verifier=valid_receipt,required_checks=('content',),max_attempts=1)
    assert outcome['state']=='VERIFIED_CANDIDATE'


@pytest.mark.parametrize('mutation',[
    {'passed':True},
    {'passed':True,'verdict':'ACCEPT','verifier':'a17','independent':True,
     'candidate_sha256':'0'*64,'checks':[{'name':'x','status':'PASS','evidence_ref':'claim'}]},
    {'passed':True,'verdict':'ACCEPT','verifier':'a18','independent':True,
     'candidate_sha256':'0'*64,'checks':[{'name':'x','status':'PASS','evidence_ref':'claim'}]},
    {'passed':True,'verdict':'ACCEPT','verifier':'a18','independent':True,
     'candidate_sha256':None,'checks':[]},
    {'passed':True,'verdict':'ACCEPT','verifier':'a18','independent':True,
     'candidate_sha256':None,'checks':[{'name':'x','status':'SKIPPED','evidence_ref':'claim'}]},
])
def test_fabricated_or_incomplete_verifier_success_fails_closed(tmp_path,monkeypatch,mutation):
    monkeypatch.setenv('ORQEVIA_DATA_DIR',str(tmp_path/'data'))
    def verifier(path):
        value=dict(mutation)
        if value.get('candidate_sha256') is None:
            value['candidate_sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
        return value
    outcome=build_verify(root=tmp_path/'run',objective='fixture',builder=lambda *_:'candidate',
        verifier=verifier,required_checks=('content',),max_attempts=1)
    assert outcome['state']=='VALIDATION_FAILED'
    assert outcome['attempts'][0]['verification']['verdict']=='REJECT'
    assert outcome['attempts'][0]['verification']['violations']


@pytest.mark.parametrize('names', [('irrelevant',), ('content', 'content'), ('content',)])
def test_required_outcomes_cannot_be_replaced_or_omitted(tmp_path, monkeypatch, names):
    monkeypatch.setenv('ORQEVIA_DATA_DIR',str(tmp_path/'data'))
    def verifier(path):
        return {**valid_receipt(path), 'checks':[
            {'name':name,'status':'PASS','evidence_ref':'fixture:executed'} for name in names]}
    result = build_verify(root=tmp_path/'run', objective='fixture', builder=lambda *_:'candidate',
        verifier=verifier, required_checks=('content','recovery'), max_attempts=1)
    assert result['state']=='VALIDATION_FAILED'
    assert result['customer_acceptance']=='NOT_OBSERVED' and result['billable'] is False
    assert 'required_check_missing:recovery' in result['attempts'][0]['verification']['violations']


@pytest.mark.parametrize('criteria', [(), ('content','content'), (' ',), 'content'])
def test_invalid_criteria_rejected_before_execution(tmp_path, criteria):
    with pytest.raises(ValueError):
        build_verify(root=tmp_path/'run', objective='fixture', builder=lambda *_:pytest.fail('builder called'),
            verifier=valid_receipt, required_checks=criteria)
    assert not (tmp_path/'run').exists()


def test_verified_candidate_is_not_commercial_acceptance(tmp_path, monkeypatch):
    monkeypatch.setenv('ORQEVIA_DATA_DIR',str(tmp_path/'data'))
    result = build_verify(root=tmp_path/'run',objective='fixture',builder=lambda *_:'candidate',
        verifier=valid_receipt,required_checks=('content',),max_attempts=1)
    assert result['state']=='VERIFIED_CANDIDATE'
    assert result['customer_acceptance']=='NOT_OBSERVED' and result['billable'] is False
