import json
import sqlite3

import pytest

from app.evidence_product import EvidenceLedger, action, canonical_bytes, make_receipt, validate_envelope, validate_receipt


def host_verifier(proof, observation):
    return proof.get('issuer_token') == 'trusted-host'


def build(tmp_path, *, health=True):
    ledger=EvidenceLedger(tmp_path/'evidence.db')
    artifact=tmp_path/'deploy.log'; artifact.write_bytes(b'deploy command exit=0\n')
    with action(ledger,namespace='demo',objective='Deploy build 17',actor={'type':'SERVICE','id':'deploy-bot'},
                authority={'scope':'staging.deploy','source':'iam:role/deployer'},idempotency_key='create:17') as item:
        item.invoke(tool_ref='deployment-cli:v1',idempotency_key='invoke:17')
        proof=lambda value:{'state':'SYSTEM_VERIFIED','issuer_token':'trusted-host',
                            'digest':{'algorithm':'sha256','value':__import__('hashlib').sha256(canonical_bytes(value)).hexdigest()}}
        iv={'exit_code':0}; hv={'status':200 if health else 503}
        invocation=item.observe('deployment-cli',iv,verification_ref=proof(iv),idempotency_key='observe:invoke:17')
        health_obs=item.observe('health-endpoint',hv,verification_ref=proof(hv),idempotency_key='observe:health:17')
        art=item.attach(artifact,idempotency_key='artifact:17')
        item.claim('Deployment command completed',state='OBSERVED',evidence_refs=[invocation],idempotency_key='claim:invoke:17')
        item.effect('Service healthy',state='VERIFIED' if health else 'FAILED',observation_refs=[health_obs],idempotency_key='effect:health:17')
        item.claim('Service is available',state='SYSTEM_VERIFIED' if health else 'CONTRADICTED',evidence_refs=[health_obs],idempotency_key='claim:health:17')
        item.verify('VERIFIED' if health else 'FAILED',[invocation,health_obs,art],idempotency_key='verify:17')
        return ledger,item,artifact


def test_standalone_happy_path_receipt_is_deterministic_and_prime_free(tmp_path):
    ledger,item,artifact=build(tmp_path)
    receipt=item.receipt(observation_verifier=host_verifier)
    assert receipt==make_receipt(item.envelope,observation_verifier=host_verifier)
    result=validate_receipt(receipt,artifact_bytes={item.envelope['artifacts'][0]['artifact_id']:artifact.read_bytes()},observation_verifier=host_verifier)
    assert result=={'verdict':'VALID','errors':[],'unresolved':[]}
    assert 'prime' not in canonical_bytes(receipt).decode().lower()
    assert ledger.verify_chain(item.action_id,namespace='demo')['verdict']=='VALID'


def test_false_tool_success_is_not_verified_effect(tmp_path):
    _,item,artifact=build(tmp_path,health=False)
    result=validate_receipt(item.receipt(observation_verifier=host_verifier),artifact_bytes={item.envelope['artifacts'][0]['artifact_id']:artifact.read_bytes()},observation_verifier=host_verifier)
    assert result['verdict']=='VALID'
    assert item.envelope['verification']['state']=='FAILED'
    assert item.envelope['effects'][0]['state']=='FAILED'


def test_artifact_tamper_and_receipt_tamper_are_detected(tmp_path):
    _,item,artifact=build(tmp_path); receipt=item.receipt(observation_verifier=host_verifier); aid=item.envelope['artifacts'][0]['artifact_id']
    assert validate_receipt(receipt,artifact_bytes={aid:b'tampered'},observation_verifier=host_verifier)['verdict']=='INVALID'
    changed=json.loads(json.dumps(receipt)); changed['envelope']['actor']['id']='attacker'
    assert validate_receipt(changed,artifact_bytes={aid:artifact.read_bytes()},observation_verifier=host_verifier)['verdict']=='INVALID'


def test_claim_reference_and_verified_effect_require_real_binding(tmp_path):
    _,item,_=build(tmp_path)
    broken=json.loads(json.dumps(item.envelope)); broken['claims'][0]['evidence_refs']=['missing']
    assert 'INVALID_REFERENCE:claim_evidence' in validate_envelope(broken)['errors']
    broken=json.loads(json.dumps(item.envelope)); broken['effects'][0]['observation_refs']=[]
    assert 'INVALID_REFERENCE:verified_effect_without_observation' in validate_envelope(broken)['errors']
    broken=json.loads(json.dumps(item.envelope)); broken['effects'][0]['observation_refs']=['missing']
    assert 'INVALID_REFERENCE:effect_observation' in validate_envelope(broken)['errors']
    broken=json.loads(json.dumps(item.envelope)); broken['verification']['evidence']=['missing']
    assert 'INVALID_REFERENCE:verification_evidence' in validate_envelope(broken)['errors']


def test_append_history_idempotency_namespace_and_chain_tamper(tmp_path):
    ledger,item,_=build(tmp_path); count=len(ledger.events(item.action_id,namespace='demo'))
    recorded = item.envelope['observations'][1]
    assert item.observe('health-endpoint', {'status': 200}, verification_ref=recorded['verification_ref'],
                        idempotency_key='observe:health:17') == recorded['observation_id']
    with pytest.raises(ValueError, match='idempotency_collision'):
        item.observe('health-endpoint', {'status': 200}, verification_ref='http:17', idempotency_key='observe:health:17')
    assert len(ledger.events(item.action_id,namespace='demo'))==count
    with pytest.raises(KeyError): ledger.get(item.action_id,namespace='other-customer')
    with sqlite3.connect(ledger.path) as db: db.execute("update evidence_events set payload_json='{}' where action_id=? and sequence=(select max(sequence) from evidence_events where action_id=?)",(item.action_id,item.action_id))
    assert ledger.verify_chain(item.action_id,namespace='demo')['verdict']=='INVALID'


def test_direct_current_envelope_tamper_breaks_chain_binding(tmp_path):
    ledger,item,_=build(tmp_path)
    with sqlite3.connect(ledger.path) as db:
        raw=json.loads(db.execute('select envelope_json from evidence_actions where action_id=?',(item.action_id,)).fetchone()[0])
        raw['actor']['id']='attacker'
        db.execute('update evidence_actions set envelope_json=? where action_id=?',(json.dumps(raw),item.action_id))
    assert ledger.verify_chain(item.action_id,namespace='demo')['verdict']=='INVALID'


def test_partial_cannot_masquerade_as_verified(tmp_path):
    _,item,_=build(tmp_path)
    changed=json.loads(json.dumps(item.envelope)); changed['verification']={'state':'VERIFIED','evidence':[]}
    changed['claims'].append({'claim_id':'unbound','text':'user accepted','state':'SYSTEM_VERIFIED','evidence_refs':[]})
    assert validate_envelope(changed)['verdict']=='INVALID'


def test_malformed_envelope_fails_closed_without_exception():
    result=validate_envelope({'schema_version':'bad'})
    assert result['verdict']=='INVALID' and 'INVALID_SCHEMA:missing_fields' in result['errors']
    for malformed in [None,[],{'schema_version':'bad','actor':None}, {'schema_version':'bad','actor':{},'authority':{},'verification':{},'claims':[None],'observations':[],'effects':[],'artifacts':[],'provenance':[],'relations':[]}]:
        assert validate_envelope(malformed)['verdict']=='INVALID'


def test_nested_malformed_envelope_and_receipt_fail_closed(tmp_path):
    _,item,_=build(tmp_path);bad=json.loads(json.dumps(item.envelope));bad['claims'][0]['evidence_refs']=None
    assert validate_envelope(bad)['verdict']=='INVALID'
    receipt=make_receipt(item.envelope);receipt['envelope']=bad
    assert validate_receipt(receipt)['verdict']=='INVALID'
    bad=json.loads(json.dumps(item.envelope));bad['artifacts'][0]['digest']=None
    assert validate_envelope(bad)['verdict']=='INVALID'


def test_sdk_rejects_nonexistent_verification_reference(tmp_path):
    ledger=EvidenceLedger(tmp_path/'evidence.db')
    with action(ledger,namespace='demo',objective='x',actor={'type':'SERVICE','id':'x'},authority={'scope':'x','source':'iam'},idempotency_key='x') as item:
        with pytest.raises(ValueError,match='verification_evidence'):
            item.verify('VERIFIED',['nonexistent'],idempotency_key='verify:x')


def test_verified_state_rejects_unverified_observation(tmp_path):
    ledger=EvidenceLedger(tmp_path/'evidence.db')
    with action(ledger,namespace='demo',objective='x',actor={'type':'SERVICE','id':'x'},authority={'scope':'x','source':'iam'},idempotency_key='x') as item:
        obs=item.observe('model-output',{'claim':'done'},verification_ref=None,idempotency_key='obs:x')
        item.verify('VERIFIED',[obs],idempotency_key='verify:x')
        assert validate_receipt(item.receipt())['verdict']=='INVALID'


def test_system_verified_observation_requires_matching_digest_and_host_verifier(tmp_path):
    ledger=EvidenceLedger(tmp_path/'evidence.db')
    with action(ledger,namespace='demo',objective='x',actor={'type':'MODEL','id':'model'},authority={'scope':'none','source':'model'},idempotency_key='x') as item:
        fake={'state':'SYSTEM_VERIFIED','issuer_token':'trusted-host','digest':{'algorithm':'sha256','value':'0'*64}}
        obs=item.observe('model-output',{'claim':'done'},verification_ref=fake,idempotency_key='obs:x')
        item.claim('done',state='SYSTEM_VERIFIED',evidence_refs=[obs],idempotency_key='claim:x')
        item.verify('VERIFIED',[obs],idempotency_key='verify:x')
        assert validate_receipt(item.receipt())['verdict']=='INVALID'
        matching=json.loads(json.dumps(item.envelope))
        matching['observations'][0]['verification_ref']['digest']={
            'algorithm':'sha256','value':__import__('hashlib').sha256(canonical_bytes({'claim':'done'})).hexdigest()}
        assert validate_envelope(matching)['verdict']=='INVALID'
        assert validate_envelope(matching,observation_verifier=lambda proof,observation: False)['verdict']=='INVALID'
        assert validate_envelope(matching,observation_verifier=host_verifier)['verdict']=='VALID'


def test_verified_effect_requires_host_verified_observation(tmp_path):
    ledger=EvidenceLedger(tmp_path/'evidence.db')
    with action(ledger,namespace='demo',objective='x',actor={'type':'MODEL','id':'model'},authority={'scope':'none','source':'model'},idempotency_key='x') as item:
        obs=item.observe('model-output',{'claim':'done'},verification_ref=None,idempotency_key='obs:x')
        item.effect('external change happened',state='VERIFIED',observation_refs=[obs],idempotency_key='effect:x')
        item.verify('FAILED',[obs],idempotency_key='verify:x')
        assert validate_receipt(item.receipt())['verdict']=='INVALID'


def test_tampered_envelope_cannot_be_laundered_by_later_mutation(tmp_path):
    ledger,item,_=build(tmp_path)
    with sqlite3.connect(ledger.path) as db:
        raw=json.loads(db.execute('select envelope_json from evidence_actions where action_id=?',(item.action_id,)).fetchone()[0])
        raw['actor']['id']='attacker'; db.execute('update evidence_actions set envelope_json=? where action_id=?',(json.dumps(raw),item.action_id))
    with pytest.raises(ValueError,match='mutation_denied'):
        item.claim('later',idempotency_key='later')


def test_supersession_appends_and_keeps_original(tmp_path):
    ledger,first,_=build(tmp_path,health=False)
    second=ledger.create(namespace='demo',objective='Correct verification context',actor={'type':'AUDITOR','id':'auditor-2'},
                         authority={'scope':'verify','source':'policy:v1'},idempotency_key='create:corrected')
    from app.evidence_product import EvidenceAction
    correction=EvidenceAction(ledger,'demo',second)
    correction.relate('CORRECTS',first.action_id,reason='first used wrong health endpoint',idempotency_key='relate:corrected')
    assert ledger.get(first.action_id,namespace='demo')['verification']['state']=='FAILED'
    assert correction.envelope['relations'][0]['record_id']==first.action_id


@pytest.mark.parametrize('field', ['action_id', 'objective', 'started_at'])
def test_missing_required_field_with_extra_key_is_rejected(tmp_path, field):
    _, item, _ = build(tmp_path)
    broken = json.loads(json.dumps(item.envelope))
    del broken[field]
    broken['unexpected_extension'] = True
    result = validate_envelope(broken)
    assert result['verdict'] == 'INVALID'
    assert 'INVALID_SCHEMA:missing_fields' in result['errors']


def test_ledger_connections_are_closed_so_the_file_can_be_deleted(tmp_path):
    db_path = tmp_path / 'evidence.db'
    ledger = EvidenceLedger(db_path)
    ledger.create(namespace='demo', objective='x', actor={'type': 'SERVICE', 'id': 'x'},
                  authority={'scope': 'x', 'source': 'iam'}, idempotency_key='create:x')
    # Each operation must close its SQLite connection eagerly. Windows locks an
    # open SQLite file and raises PermissionError here if a connection leaks.
    db_path.unlink()
    assert not db_path.exists()


def test_duplicate_and_cross_namespace_evidence_identifiers_rejected(tmp_path):
    _, item, _ = build(tmp_path)
    original = item.envelope
    for duplicate in ("observation", "artifact_collision"):
        bad = json.loads(json.dumps(original))
        if duplicate == "observation":
            bad["observations"].append(dict(bad["observations"][0]))
        else:
            bad["artifacts"][0]["artifact_id"] = bad["observations"][0]["observation_id"]
        assert "INVALID_SCHEMA:duplicate_evidence_identifier" in validate_envelope(bad)["errors"]


@pytest.mark.parametrize("field,value", [
    ("identifier", []), ("identifier", None), ("reference", {}), ("state", []),
    ("digest", None), ("digest", "z" * 64), ("numeric", float("nan")),
    ("numeric", float("inf")),
])
def test_malformed_nested_values_fail_closed(tmp_path, field, value):
    _, item, _ = build(tmp_path)
    bad = json.loads(json.dumps(item.envelope))
    if field == "identifier":
        bad["observations"][0]["observation_id"] = value
    elif field == "reference":
        bad["claims"][0]["evidence_refs"] = [value]
    elif field == "state":
        bad["claims"][0]["state"] = value
    elif field == "digest":
        bad["artifacts"][0]["digest"]["value"] = value
    else:
        bad["observations"][0]["value"] = value
    assert validate_envelope(bad)["verdict"] == "INVALID"


@pytest.mark.parametrize("objective", ["", "   ", None, 42, [], {}])
def test_invalid_objective_rejected_before_ledger_write(tmp_path, objective):
    _, item, _ = build(tmp_path)
    bad = dict(item.envelope, objective=objective)
    assert "INVALID_SCHEMA:objective" in validate_envelope(bad)["errors"]
    ledger = EvidenceLedger(tmp_path / "invalid-objective.db")
    with pytest.raises(ValueError, match="INVALID_SCHEMA:objective"):
        ledger.create(namespace="demo", objective=objective,
                      actor={"type": "SERVICE", "id": "fixture"},
                      authority={"scope": "test", "source": "iam"})
    assert ledger.query(namespace="demo") == []


def test_artifact_only_cannot_be_host_verified_claim(tmp_path):
    _, item, artifact = build(tmp_path)
    bad = json.loads(json.dumps(item.envelope))
    aid = bad["artifacts"][0]["artifact_id"]
    bad["claims"][1]["evidence_refs"] = [aid]
    result = validate_envelope(bad, artifact_bytes={aid: artifact.read_bytes()}, observation_verifier=host_verifier)
    assert "INVALID_REFERENCE:system_claim_without_host_verified_evidence" in result["errors"]


def test_nonfinite_canonical_json_rejected_and_receipt_invalid(tmp_path):
    with pytest.raises(ValueError):
        canonical_bytes({"value": float("nan")})
    _, item, _ = build(tmp_path)
    receipt = make_receipt(item.envelope)
    receipt["envelope"]["observations"][0]["value"] = float("inf")
    assert validate_receipt(receipt)["verdict"] == "INVALID"


def test_creation_idempotency_is_bound_to_request_and_namespace(tmp_path):
    ledger = EvidenceLedger(tmp_path / "request.db")
    request = dict(namespace="demo", objective="first", actor={"type":"SERVICE","id":"x"},
                   authority={"scope":"test","source":"iam"}, inputs=[{"value":1}], idempotency_key="create:req")
    first = ledger.create(**request)
    assert ledger.create(**request)["action_id"] == first["action_id"]
    for changed in ({"objective":"second"}, {"inputs":[{"value":2}]},
                    {"actor":{"type":"SERVICE","id":"other"}},
                    {"authority":{"scope":"other","source":"iam"}}, {"action_id":"other"}):
        with pytest.raises(ValueError, match="idempotency_collision"):
            ledger.create(**{**request, **changed})
    with pytest.raises(KeyError, match="UNKNOWN_ACTION"):
        ledger.create(**{**request, "namespace":"other"})
    assert len(ledger.events(first["action_id"], namespace="demo")) == 1
    assert ledger.verify_chain(first["action_id"], namespace="demo")["verdict"] == "VALID"


def test_creation_key_cannot_replay_mutation(tmp_path):
    ledger, item, _ = build(tmp_path)
    with pytest.raises(ValueError, match="idempotency_collision"):
        ledger.create(namespace="demo", objective="Deploy build 17",
                      actor={"type":"SERVICE","id":"deploy-bot"},
                      authority={"scope":"staging.deploy","source":"iam:role/deployer"},
                      idempotency_key="invoke:17")


def test_creation_replay_rejects_corrupted_record(tmp_path):
    ledger = EvidenceLedger(tmp_path / "replay.db")
    request = dict(namespace="demo", objective="first", actor={"type": "SERVICE", "id": "x"},
                   authority={"scope": "test", "source": "iam"}, idempotency_key="create:req")
    first = ledger.create(**request)
    with sqlite3.connect(ledger.path) as db:
        db.execute("update evidence_actions set envelope_json='{}' where action_id=?", (first["action_id"],))
    with pytest.raises(ValueError, match="creation_replay_denied"):
        ledger.create(**request)


def test_mutation_checks_chain_inside_write_transaction(tmp_path, monkeypatch):
    ledger, item, _ = build(tmp_path)
    original = ledger._verify_chain_in_snapshot
    calls = []

    def check(db, action_id, *, namespace):
        assert db.in_transaction
        with sqlite3.connect(ledger.path, timeout=0) as other:
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                other.execute("begin immediate")
        calls.append(action_id)
        return original(db, action_id, namespace=namespace)

    monkeypatch.setattr(ledger, "_verify_chain_in_snapshot", check)
    item.claim("new evidence", idempotency_key="claim:transaction")
    assert calls == [item.action_id]


def test_legacy_creation_history_readable_but_unverified_replay_denied(tmp_path, monkeypatch):
    ledger = EvidenceLedger(tmp_path / "legacy.db")
    request = dict(
        namespace="demo",
        objective="historical synthetic fixture",
        actor={"type": "SERVICE", "id": "fixture"},
        authority={"scope": "test", "source": "iam"},
        idempotency_key="create:legacy",
    )
    original_append = ledger._append

    def append_legacy(db, action_id, key, event_type, created_at, payload):
        # Reproduce the old creation event shape before hashing, rather than
        # modifying a protected event after the fact.
        legacy_payload = dict(payload)
        if event_type == "ACTION_CREATED":
            legacy_payload.pop("creation_request_digest", None)
        return original_append(db, action_id, key, event_type, created_at, legacy_payload)

    with monkeypatch.context() as legacy:
        legacy.setattr(ledger, "_append", append_legacy)
        first = ledger.create(**request)

    reopened = EvidenceLedger(ledger.path)
    action_id = first["action_id"]
    before = reopened.events(action_id, namespace="demo")
    assert "creation_request_digest" not in json.loads(before[0]["payload_json"])
    assert reopened.get(action_id, namespace="demo") == first
    assert reopened.verify_chain(action_id, namespace="demo")["verdict"] == "VALID"
    with pytest.raises(ValueError, match="legacy_creation_replay_unverified"):
        reopened.create(**request)
    assert reopened.events(action_id, namespace="demo") == before
    assert reopened.get(action_id, namespace="demo") == first
    assert reopened.verify_chain(action_id, namespace="demo")["verdict"] == "VALID"


def test_mutation_idempotency_key_bound_to_operation_type(tmp_path):
    ledger, item, _ = build(tmp_path)
    original = ledger.get(item.action_id, namespace="demo")
    events = ledger.events(item.action_id, namespace="demo")
    # A creation, invocation or observation key cannot acknowledge a claim.
    for key in ("create:17", "invoke:17", "observe:health:17"):
        with pytest.raises(ValueError, match="idempotency_collision"):
            item.claim("synthetic conflicting operation", idempotency_key=key)
    assert ledger.get(item.action_id, namespace="demo") == original
    assert ledger.events(item.action_id, namespace="demo") == events
    assert ledger.verify_chain(item.action_id, namespace="demo")["verdict"] == "VALID"


@pytest.mark.parametrize("payload", ["{", "null", "[]", '{"value":NaN}'])
def test_malformed_stored_event_payload_fails_closed(tmp_path, payload):
    ledger, item, _ = build(tmp_path)
    with sqlite3.connect(ledger.path) as db:
        db.execute(
            "update evidence_events set payload_json=? where action_id=? and sequence="
            "(select max(sequence) from evidence_events where action_id=?)",
            (payload, item.action_id, item.action_id),
        )
    before = ledger.events(item.action_id, namespace="demo")
    result = ledger.verify_chain(item.action_id, namespace="demo")
    assert result["verdict"] == "INVALID"
    assert "LEDGER_INTEGRITY:invalid_event_payload" in result["errors"]
    with pytest.raises(ValueError, match="mutation_denied"):
        item.claim("synthetic follow-up", idempotency_key="claim:corrupted")
    assert ledger.events(item.action_id, namespace="demo") == before


@pytest.mark.parametrize("payload", ["{", "null", "[]", '{"value":Infinity}'])
def test_malformed_stored_envelope_fails_closed(tmp_path, payload):
    ledger, item, _ = build(tmp_path)
    with sqlite3.connect(ledger.path) as db:
        db.execute(
            "update evidence_actions set envelope_json=? where action_id=?",
            (payload, item.action_id),
        )
    result = ledger.verify_chain(item.action_id, namespace="demo")
    assert result["verdict"] == "INVALID"
    assert "LEDGER_INTEGRITY:invalid_envelope_payload" in result["errors"]
    with pytest.raises(ValueError, match="mutation_denied"):
        item.claim("synthetic follow-up", idempotency_key="claim:corrupted")


def test_sdk_replay_returns_durable_ids_and_rejects_changed_content(tmp_path):
    from app.evidence_product import EvidenceAction

    ledger, item, artifact = build(tmp_path)
    before = ledger.events(item.action_id, namespace="demo")
    envelope = item.envelope
    reopened = EvidenceAction(EvidenceLedger(ledger.path), "demo", envelope)
    observation = envelope["observations"][1]
    assert reopened.observe("health-endpoint", observation["value"],
                            verification_ref=observation["verification_ref"],
                            idempotency_key="observe:health:17") == observation["observation_id"]
    claim = envelope["claims"][0]
    assert reopened.claim(claim["text"], state=claim["state"], evidence_refs=claim["evidence_refs"],
                          idempotency_key="claim:invoke:17") == claim["claim_id"]
    effect = envelope["effects"][0]
    assert reopened.effect(effect["description"], state=effect["state"],
                           observation_refs=effect["observation_refs"],
                           idempotency_key="effect:health:17") == effect["effect_id"]
    assert reopened.attach(artifact, idempotency_key="artifact:17") == envelope["artifacts"][0]["artifact_id"]
    with pytest.raises(ValueError, match="idempotency_collision"):
        reopened.claim("changed", idempotency_key="claim:invoke:17")
    with pytest.raises(ValueError, match="idempotency_collision"):
        reopened.invoke(tool_ref="different-tool", idempotency_key="invoke:17")
    artifact.write_bytes(b"changed fixture")
    with pytest.raises(ValueError, match="idempotency_collision"):
        reopened.attach(artifact, idempotency_key="artifact:17")
    assert ledger.events(item.action_id, namespace="demo") == before
    assert ledger.get(item.action_id, namespace="demo") == envelope
    assert ledger.verify_chain(item.action_id, namespace="demo")["verdict"] == "VALID"


def test_legacy_sdk_mutation_remains_readable_but_replay_denied(tmp_path, monkeypatch):
    ledger, item, _ = build(tmp_path)
    original_append = ledger._append

    def append_legacy(db, action_id, key, event_type, created_at, payload):
        return original_append(db, action_id, key, event_type, created_at,
                               {k: v for k, v in payload.items() if k != "mutation_request_digest"})

    with monkeypatch.context() as legacy:
        legacy.setattr(ledger, "_append", append_legacy)
        item.claim("historical fixture", idempotency_key="claim:legacy")
    before = ledger.events(item.action_id, namespace="demo")
    with pytest.raises(ValueError, match="legacy_mutation_replay_unverified"):
        item.claim("historical fixture", idempotency_key="claim:legacy")
    assert ledger.events(item.action_id, namespace="demo") == before
    assert ledger.verify_chain(item.action_id, namespace="demo")["verdict"] == "VALID"


def test_sdk_duplicate_evidence_ids_rejected_without_mutating_ledger(tmp_path):
    from app.evidence_product import EvidenceAction

    ledger, item, artifact = build(tmp_path)
    before = ledger.get(item.action_id, namespace="demo")
    events = ledger.events(item.action_id, namespace="demo")
    stale = EvidenceAction(EvidenceLedger(ledger.path), "demo", before)
    obs = before["observations"][0]["observation_id"]
    art = before["artifacts"][0]["artifact_id"]
    for identifier in (obs, art):
        with pytest.raises(ValueError, match="duplicate_evidence_identifier"):
            stale.observe("duplicate", 1, observation_id=identifier, idempotency_key="new:obs:" + identifier)
        with pytest.raises(ValueError, match="duplicate_evidence_identifier"):
            stale.attach(artifact, artifact_id=identifier, idempotency_key="new:art:" + identifier)
    assert ledger.get(item.action_id, namespace="demo") == before
    assert ledger.events(item.action_id, namespace="demo") == events
    assert ledger.verify_chain(item.action_id, namespace="demo")["verdict"] == "VALID"


def test_sdk_verification_uses_current_transaction_snapshot(tmp_path):
    from app.evidence_product import EvidenceAction

    ledger, item, _ = build(tmp_path)
    stale = EvidenceAction(EvidenceLedger(ledger.path), "demo", item.envelope)
    observation = item.observe("new fixture", 1, idempotency_key="observe:later")
    result = stale.verify("PARTIAL", [observation], idempotency_key="verify:later")
    assert result["verification"] == {"state": "PARTIAL", "evidence": [observation]}
    assert ledger.verify_chain(item.action_id, namespace="demo")["verdict"] == "VALID"


def test_namespace_reassignment_cannot_expose_another_envelope(tmp_path):
    ledger, item, _ = build(tmp_path)
    before = ledger.events(item.action_id, namespace="demo")
    with sqlite3.connect(ledger.path) as db:
        db.execute("update evidence_actions set namespace=? where action_id=?",
                   ("other", item.action_id))
    # The envelope and all event digests remain byte-identical. A matching
    # SQL namespace alone must not establish the original evidence identity.
    assert ledger.verify_chain(item.action_id, namespace="other")["verdict"] == "INVALID"
    assert "LEDGER_INTEGRITY:envelope_identity" in ledger.verify_chain(
        item.action_id, namespace="other")["errors"]
    for read in (lambda: ledger.get(item.action_id, namespace="other"),
                 lambda: ledger.query(namespace="other"),
                 lambda: ledger.events(item.action_id, namespace="other")):
        with pytest.raises(ValueError, match="envelope_identity"):
            read()
    with pytest.raises(KeyError, match="UNKNOWN_ACTION"):
        ledger.get(item.action_id, namespace="demo")
    with pytest.raises(ValueError, match="mutation_denied"):
        ledger.mutate(item.action_id, namespace="other", event_type="TEST",
                      idempotency_key="relocated", apply=lambda e: None)
    with sqlite3.connect(ledger.path) as db:
        db.execute("update evidence_actions set namespace=? where action_id=?",
                   ("demo", item.action_id))
    assert ledger.events(item.action_id, namespace="demo") == before
    assert ledger.verify_chain(item.action_id, namespace="demo")["verdict"] == "VALID"


@pytest.mark.parametrize("field", ["action_id", "namespace"])
def test_mutation_cannot_rebind_envelope_identity(tmp_path, field):
    ledger, item, _ = build(tmp_path)
    before = ledger.get(item.action_id, namespace="demo")
    events = ledger.events(item.action_id, namespace="demo")

    def rebind(envelope):
        if field == "action_id":
            envelope["action_id"] = "other"
        else:
            envelope["provenance"]["namespace"] = "other"

    with pytest.raises(ValueError, match="envelope_identity"):
        ledger.mutate(item.action_id, namespace="demo", event_type="TEST",
                      idempotency_key="rebind", apply=rebind)
    assert ledger.get(item.action_id, namespace="demo") == before
    assert ledger.events(item.action_id, namespace="demo") == events
    assert ledger.verify_chain(item.action_id, namespace="demo")["verdict"] == "VALID"


def test_verified_read_binds_envelope_and_chain_to_same_snapshot(tmp_path, monkeypatch):
    ledger, item, _ = build(tmp_path)
    with sqlite3.connect(ledger.path) as db:
        assert db.execute("pragma journal_mode=wal").fetchone()[0] == "wal"
    original = ledger._verify_chain_in_snapshot
    before = item.envelope
    before_head = ledger.verify_chain(item.action_id, namespace="demo")["head"]
    changed = dict(before, objective="unverified concurrent fixture")

    def verify_then_change(db, action_id, *, namespace):
        assert db.in_transaction
        result = original(db, action_id, namespace=namespace)
        with sqlite3.connect(ledger.path) as writer:
            writer.execute("update evidence_actions set envelope_json=? where action_id=?",
                           (canonical_bytes(changed).decode(), action_id))
        return result

    with monkeypatch.context() as race:
        race.setattr(ledger, "_verify_chain_in_snapshot", verify_then_change)
        envelope, integrity = ledger.read_with_integrity(item.action_id, namespace="demo")
    assert envelope == before
    assert integrity["verdict"] == "VALID" and integrity["head"] == before_head
    envelope, integrity = ledger.read_with_integrity(item.action_id, namespace="demo")
    assert envelope is None and integrity["verdict"] == "INVALID"


def test_verified_read_and_replays_decode_envelope_once(tmp_path, monkeypatch):
    ledger = EvidenceLedger(tmp_path / "decode.db")
    request = dict(namespace="demo", objective="Decode fixture",
                   actor={"type": "SERVICE", "id": "fixture"},
                   authority={"scope": "test", "source": "fixture"},
                   idempotency_key="create:fixture")
    envelope = ledger.create(**request)
    action_id = envelope["action_id"]
    mutation = dict(namespace="demo", event_type="FIXTURE",
                    idempotency_key="mutate:fixture", request={"fixture": True})
    ledger.mutate(action_id, apply=lambda value: None, **mutation)
    with sqlite3.connect(ledger.path) as db:
        raw = db.execute("select envelope_json from evidence_actions where action_id=?",
                         (action_id,)).fetchone()[0]
    original = json.loads
    decodes = []

    def counted(value, *args, **kwargs):
        if value == raw:
            decodes.append(value)
        return original(value, *args, **kwargs)

    monkeypatch.setattr(json, "loads", counted)
    read, integrity = ledger.read_with_integrity(action_id, namespace="demo")
    assert read == envelope and integrity["verdict"] == "VALID"
    assert len(decodes) == 1
    assert ledger.create(**request) == envelope
    assert len(decodes) == 2

    def forbidden(value):
        raise AssertionError("idempotent replay reapplied mutation")

    assert ledger.mutate(action_id, apply=forbidden, **mutation) == envelope
    assert len(decodes) == 3
    read["objective"] = "caller mutation"
    assert ledger.read_with_integrity(action_id, namespace="demo")[0] == envelope
    assert len(decodes) == 4
    assert ledger.verify_chain(action_id, namespace="demo")["verdict"] == "VALID"
    assert len(decodes) == 5


def test_replays_do_not_reserve_writer_and_keep_snapshot_validation(tmp_path, monkeypatch):
    ledger = EvidenceLedger(tmp_path / "replay.db")
    request = dict(namespace="demo", objective="Replay", actor={"type": "SERVICE", "id": "test"},
                   authority={"scope": "test", "source": "test"}, idempotency_key="create")
    envelope = ledger.create(**request)
    aid = envelope["action_id"]
    mutation = dict(namespace="demo", event_type="FIXTURE", idempotency_key="mutate", request={"x": 1})
    envelope = ledger.mutate(aid, apply=lambda value: None, **mutation)
    original = ledger._verify_chain_in_snapshot
    calls = []

    def check(db, action_id, *, namespace):
        assert db.in_transaction
        with sqlite3.connect(ledger.path, timeout=0) as other:
            other.execute("begin immediate")
            other.rollback()
        calls.append(action_id)
        return original(db, action_id, namespace=namespace)

    monkeypatch.setattr(ledger, "_verify_chain_in_snapshot", check)
    def forbidden(value):
        raise AssertionError("replay applied callback")
    assert ledger.create(**request) == envelope
    assert ledger.mutate(aid, apply=forbidden, **mutation) == envelope
    assert calls == [aid, aid]


def test_concurrent_first_requests_are_rechecked_under_writer(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier, RLock
    path = tmp_path / "race.db"
    first, second = EvidenceLedger(path), EvidenceLedger(path)
    # Simulate separate processes: the local coordination lock is not the
    # correctness boundary. Independent locks must still reconcile in SQLite.
    second._lock = RLock()
    request = dict(namespace="demo", objective="Race", actor={"type": "SERVICE", "id": "test"},
                   authority={"scope": "test", "source": "test"}, idempotency_key="create")
    def race(fn):
        gate = Barrier(2)
        def call(ledger):
            gate.wait(timeout=5)
            return fn(ledger)
        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(call, (first, second)))
    a, b = race(lambda ledger: ledger.create(**request))
    assert a == b
    calls = []
    def mutate(ledger):
        def apply(value):
            calls.append(1)
            value["observations"].append({"fixture": True})
        return ledger.mutate(a["action_id"], namespace="demo", event_type="FIXTURE",
                             idempotency_key="mutate", request={"x": 1}, apply=apply)
    a2, b2 = race(mutate)
    assert a2 == b2 and len(calls) == 1
    assert first.verify_chain(a["action_id"], namespace="demo")["verdict"] == "VALID"
    assert len(first.events(a["action_id"], namespace="demo")) == 2



def test_ledger_coordination_is_path_scoped(tmp_path):
    path = tmp_path / "shared.db"
    first = EvidenceLedger(path)
    second = EvidenceLedger(path.resolve(), read_only=True)
    other = EvidenceLedger(tmp_path / "other.db")
    assert first._lock is second._lock
    assert first._lock is not other._lock
