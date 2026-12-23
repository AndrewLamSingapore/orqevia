"""Temporary persisted Objective/queue fixtures, not live qualification.

The patch changes source labels only. Completion is not verification and model
text never becomes Objective, registry, artifact or signing authority.
"""
from copy import deepcopy
import hashlib
import json
from types import SimpleNamespace
import uuid

import pytest
from fastapi import HTTPException


CREATED = '2026-10-08T00:00:00+00:00'
UPDATED = '2026-10-08T00:00:01+00:00'
STARTED = '2026-10-08T00:00:02+00:00'
COMPLETED = '2026-10-08T00:00:03+00:00'


@pytest.fixture
def domain(tmp_path, monkeypatch):
    # Queue is constructed at import. No import until its temporary path exists.
    monkeypatch.setenv('ORQEVIA_DATA_DIR', str(tmp_path))
    monkeypatch.setenv('ORQEVIA_COMPUTE_QUEUE_DB', str(tmp_path / 'fixture-queue.db'))
    monkeypatch.setenv('ORQEVIA_RUNTIME_REVISION', 'a' * 40)
    monkeypatch.setenv('ORQEVIA_RUNTIME_IMAGE_DIGEST', 'sha256:' + 'b' * 64)
    monkeypatch.setenv('ORQEVIA_INTERFACE_HOST_ID', 'ABEX')
    from app import objective_api
    def authenticate(token):
        if token != 'fixture-owner':
            raise HTTPException(401, 'Owner authentication required')
    monkeypatch.setattr(objective_api, 'authenticate_owner', authenticate)
    monkeypatch.setattr(objective_api.compute_queue_api, 'queue',
        SimpleNamespace(get=lambda _: pytest.fail('Zero-job Objective must not read the queue')))
    return objective_api


def persist(domain, steps, *, recorded=True, state='submitted', turn=None):
    task_id = str(uuid.uuid4())
    db = domain.connect()
    db.execute('INSERT INTO objectives VALUES(?,?,?,?)',
        (task_id, hashlib.sha256(b'public synthetic fixture').hexdigest(), state, json.dumps(steps)))
    if recorded:
        db.execute('INSERT INTO objective_metadata VALUES(?,?,?,?)', (task_id, 0, CREATED, UPDATED))
    domain.store_runtime(db, task_id, 0)
    if turn is not None:
        db.execute('INSERT INTO objective_turns VALUES(?,?,?,?,?,?)',
            (task_id, 1, 'fixture-turn', 'c' * 64, turn['state'], json.dumps(turn['steps'])))
        if recorded:
            db.execute('INSERT INTO objective_metadata VALUES(?,?,?,?)',
                (task_id, 1, STARTED, COMPLETED))
        domain.store_runtime(db, task_id, 1)
    db.commit(); db.close()
    return task_id


def saved_rows(domain):
    db = domain.connect(read_only=True)
    try:
        return {name: db.execute('SELECT * FROM ' + name + ' ORDER BY 1,2').fetchall()
            for name in ('objectives', 'objective_turns', 'objective_metadata', 'objective_runtime')}
    finally:
        db.close()


@pytest.mark.parametrize('dispatch', [
    {'state': 'COMPLETED', 'model_backend': 'deterministic', 'artifact': {'artifact_id': 'd' * 32}},
    {'state': 'COMPLETED', 'model_backend': 'none', 'result': 'Public synthetic identity report'},
])
def test_zero_job_completion_labels_persisted_objective_not_queue_without_verification(domain, dispatch):
    task_id = persist(domain, [{'capability': 'responsibility.a19', 'dispatch': dispatch}])
    before = saved_rows(domain)
    value = domain.get_read_only(task_id, 'fixture-owner')
    metadata = value['execution_metadata']
    assert value['state'] == 'COMPLETED'
    assert metadata['provenance']['state'] == 'OBJECTIVE_DISPATCH'
    assert metadata['provenance']['timestamps'] == 'OBJECTIVE_METADATA'
    assert metadata['provenance']['timestamp_fields'] == dict(created_at='OBJECTIVE_METADATA',
        started_at='UNAVAILABLE', completed_at='OBJECTIVE_METADATA', updated_at='OBJECTIVE_METADATA')
    assert (metadata['created_at'], metadata['started_at'], metadata['completed_at'], metadata['updated_at']) == (
        CREATED, None, UPDATED, UPDATED)
    assert metadata['jobs'] == [] and metadata['agent_execution'] == []
    assert metadata['inference_attempts']['status'] == 'NOT_APPLICABLE'
    assert metadata['model_content_is_authoritative_metadata'] is False
    assert metadata['provenance']['artifact'] == 'ARTIFACT_STORE'
    assert metadata['provenance']['verification'] == 'VERIFIER'
    if value['result'] is not None:
        assert value['result']['authoritative'] is False
        assert value['result']['verification_status'] == 'UNVERIFIED'
        assert value['result']['may_update_truth_plane'] is False
    assert saved_rows(domain) == before


@pytest.mark.parametrize('step_state', ['blocked', 'failed'])
def test_zero_job_failure_source_and_original_terminal_observation_time(domain, step_state):
    task_id = persist(domain, [{'capability': 'responsibility.a19', 'state': step_state}])
    metadata = domain.get_read_only(task_id, 'fixture-owner')['execution_metadata']
    assert metadata['state'] == 'COMPLETED_WITH_FAILURES'
    assert metadata['provenance']['state'] == 'OBJECTIVE_DISPATCH'
    assert metadata['provenance']['timestamps'] == 'OBJECTIVE_METADATA'
    assert metadata['completed_at'] == UPDATED and metadata['started_at'] is None
    assert metadata['lifecycle']['completed_at_source'] == 'TERMINAL_STATE_OBSERVED_AT_OBJECTIVE_UPDATE'
    assert metadata['lifecycle']['started_at_reason'] == (
        'NO_EXECUTION_STARTED_DISPATCH_BLOCKED' if step_state == 'blocked' else 'NO_EXECUTION_START_RECORDED')


def test_unrecorded_zero_job_time_is_unavailable_not_zero_now_or_model_timestamp(domain):
    task_id = persist(domain, [{'capability': 'responsibility.a19',
        'dispatch': {'state': 'COMPLETED', 'model_backend': 'none',
            'result': 'Model-claimed execution time 2020-01-01T00:00:00Z'}}], recorded=False)
    value = domain.get_read_only(task_id, 'fixture-owner')
    metadata = value['execution_metadata']
    assert metadata['provenance']['state'] == 'OBJECTIVE_DISPATCH'
    assert metadata['provenance']['timestamps'] == 'UNAVAILABLE'
    assert all(metadata[field] is None for field in ('created_at', 'started_at', 'completed_at', 'updated_at'))
    assert value['result']['authoritative'] is False and value['result']['verification_status'] == 'UNVERIFIED'


def queue_fixture(domain, monkeypatch, *, status='completed', mixed=False, recorded=True):
    job = dict(id=str(uuid.uuid4()), agent='a19', model='fixture-model', provider='fixture-provider',
        status=status, result='MODEL status: VERIFIED', error=None, created_at=CREATED,
        started_at=None if status == 'queued' else STARTED,
        completed_at=COMPLETED if status == 'completed' else None)
    calls = []
    def get(key):
        calls.append(key)
        assert key == job['id']
        return deepcopy(job)
    monkeypatch.setattr(domain.compute_queue_api, 'queue', SimpleNamespace(get=get))
    steps = [{'capability': 'responsibility.a19', 'dispatch': {'job': {'id': job['id'], 'agent': 'a19'}}}]
    if mixed:
        steps.append({'capability': 'responsibility.a18',
            'dispatch': {'state': 'COMPLETED', 'model_backend': 'deterministic', 'artifact': {'artifact_id': 'd' * 32}}})
    return persist(domain, steps, recorded=recorded), job, calls


@pytest.mark.parametrize('status,expected_state', [('queued', 'WAITING FOR RESOURCE'),
    ('running', 'RUNNING'), ('completed', 'COMPLETED'), ('failed', 'COMPLETED_WITH_FAILURES')])
def test_existing_queue_state_times_and_model_non_authority_are_preserved(domain, monkeypatch, status, expected_state):
    task_id, job, calls = queue_fixture(domain, monkeypatch, status=status)
    value = domain.get_read_only(task_id, 'fixture-owner')
    metadata = value['execution_metadata']
    assert value['state'] == expected_state
    assert metadata['provenance']['state'] == 'QUEUE'
    assert metadata['provenance']['timestamps'] == ('OBJECTIVE_METADATA' if status == 'queued'
        else 'OBJECTIVE_METADATA_AND_QUEUE')
    assert metadata['provenance']['timestamp_fields']['created_at'] == 'OBJECTIVE_METADATA'
    assert metadata['provenance']['timestamp_fields']['started_at'] == (
        'UNAVAILABLE' if status == 'queued' else 'QUEUE')
    assert metadata['created_at'] == CREATED and metadata['started_at'] == job['started_at']
    assert metadata['completed_at'] == (COMPLETED if status == 'completed' else
        STARTED if status == 'failed' else None)
    assert metadata['updated_at'] == (COMPLETED if status == 'completed' else
        UPDATED if status == 'queued' else STARTED)
    assert metadata['jobs'][0]['job_id'] == job['id'] and calls == [job['id']]
    assert metadata['model_content_is_authoritative_metadata'] is False
    if status == 'completed':
        assert value['result']['type'] == 'MODEL_CONTENT'
        assert value['result']['authoritative'] is False and value['result']['may_update_truth_plane'] is False
        assert value['result']['verification_status'] == 'VERIFY_REQUIRED'


def test_mixed_current_turn_state_has_both_domain_sources(domain, monkeypatch):
    task_id, job, _ = queue_fixture(domain, monkeypatch, mixed=True)
    metadata = domain.get_read_only(task_id, 'fixture-owner')['execution_metadata']
    assert metadata['state'] == 'COMPLETED'
    assert metadata['provenance']['state'] == 'QUEUE_AND_OBJECTIVE_DISPATCH'
    assert metadata['provenance']['timestamps'] == 'OBJECTIVE_METADATA_AND_QUEUE'
    assert metadata['created_at'] == CREATED and metadata['completed_at'] == COMPLETED
    assert len(metadata['jobs']) == 1


def test_current_zero_job_turn_does_not_borrow_old_queue_provenance_or_times(domain, monkeypatch):
    task_id, job, _ = queue_fixture(domain, monkeypatch)
    db = domain.connect()
    db.execute('INSERT INTO objective_turns VALUES(?,?,?,?,?,?)', (task_id, 1, 'fixture-turn',
        'c' * 64, 'submitted', json.dumps([{'capability': 'responsibility.a19',
            'dispatch': {'state': 'COMPLETED', 'model_backend': 'deterministic', 'artifact': {'artifact_id': 'd' * 32}}}])))
    db.execute('INSERT INTO objective_metadata VALUES(?,?,?,?)', (task_id, 1, UPDATED, STARTED))
    domain.store_runtime(db, task_id, 1); db.commit(); db.close()
    metadata = domain.get_read_only(task_id, 'fixture-owner')['execution_metadata']
    assert metadata['revision'] == 1 and metadata['jobs'] == []
    assert metadata['provenance']['state'] == 'OBJECTIVE_DISPATCH'
    assert metadata['provenance']['timestamps'] == 'OBJECTIVE_METADATA'
    assert (metadata['created_at'], metadata['completed_at'], metadata['updated_at']) == (UPDATED, STARTED, STARTED)


def test_interrupted_turn_keeps_reconciliation_and_objective_domain(domain):
    task_id = persist(domain, [], turn={'state': 'dispatching', 'steps': []})
    metadata = domain.get_read_only(task_id, 'fixture-owner')['execution_metadata']
    assert metadata['state'] == 'reconciliation_required'
    assert metadata['provenance']['state'] == 'OBJECTIVE_DISPATCH'
    assert metadata['started_at'] is None and metadata['completed_at'] is None
    assert metadata['created_at'] == STARTED and metadata['updated_at'] == COMPLETED


def test_legacy_queue_only_timestamps_keep_queue_provenance(domain, monkeypatch):
    task_id, job, _ = queue_fixture(domain, monkeypatch, recorded=False)
    metadata = domain.get_read_only(task_id, 'fixture-owner')['execution_metadata']
    assert metadata['provenance']['state'] == 'QUEUE'
    assert metadata['provenance']['timestamps'] == 'QUEUE'
    assert metadata['provenance']['timestamp_fields'] == dict(created_at='QUEUE',
        started_at='QUEUE', completed_at='QUEUE', updated_at='QUEUE')
    assert metadata['created_at'] == job['created_at'] and metadata['completed_at'] == job['completed_at']


def test_identical_objective_and_queue_update_records_disclose_both_sources(domain, monkeypatch):
    task_id, job, _ = queue_fixture(domain, monkeypatch)
    db = domain.connect()
    db.execute('UPDATE objective_metadata SET updated_at=? WHERE task=?', (COMPLETED, task_id))
    db.commit(); db.close()
    metadata = domain.get_read_only(task_id, 'fixture-owner')['execution_metadata']
    assert metadata['updated_at'] == COMPLETED
    assert metadata['provenance']['timestamp_fields']['updated_at'] == 'OBJECTIVE_METADATA_AND_QUEUE'
    assert metadata['provenance']['timestamp_fields']['completed_at'] == 'QUEUE'


def test_unauthenticated_read_rejects_before_objective_or_queue_access(domain, monkeypatch):
    monkeypatch.setattr(domain, 'connect', lambda **_: pytest.fail('Unauthorized read must not touch data'))
    with pytest.raises(HTTPException) as error:
        domain.get_read_only(str(uuid.uuid4()), None)
    assert error.value.status_code == 401


@pytest.mark.parametrize('revision', [0, 1])
@pytest.mark.parametrize('partial', [False, True])
def test_interrupted_inference_projects_exact_receipts_without_replay(domain, monkeypatch, tmp_path, revision, partial):
    from app.job_queue import JobQueue
    from app.agent_dispatch_api import objective_inference_identity

    plan = ['responsibility.a02', 'responsibility.a03']
    initial = [{'capability': 'responsibility.a19', 'dispatch': {'state': 'COMPLETED', 'model_backend': 'deterministic'}}]
    task = (persist(domain, plan, state='dispatching') if revision == 0
            else persist(domain, initial, turn={'state': 'dispatching', 'steps': []}))
    db = domain.connect()
    domain.store_inference_plan(db, task, revision, plan)
    db.commit(); db.close()
    path = tmp_path / 'recovery-queue.db'
    q = JobQueue(path)
    ids = []
    for capability in plan[:1] if partial else plan:
        key, _ = objective_inference_identity(task, revision, capability)
        job = q.submit(agent='a02', prompt=capability, idempotency_key=key,
            before_admission=lambda agent, submission_key, digest: domain.record_inference_intent(
                task, revision, capability, agent, submission_key, digest))
        ids.append(job['id'])
    restarted = JobQueue(path)
    monkeypatch.setattr(domain.compute_queue_api, 'queue', restarted)
    monkeypatch.setattr(restarted, 'submit', lambda **_: pytest.fail('Recovery must never submit'))
    before = saved_rows(domain)
    value = domain.get_read_only(task, 'fixture-owner')
    assert value['revision'] == revision
    assert value['state'] == ('reconciliation_required' if partial else 'WAITING FOR RESOURCE')
    current = [step for step in value['steps'] if step['revision'] == revision]
    assert [step['capability'] for step in current] == plan
    assert [step['job']['id'] for step in current if 'job' in step] == ids
    assert all(step['dispatch']['execution_model'] == 'RECOVERED_QUEUE_RECEIPT'
               for step in current if 'job' in step)
    assert value['execution_metadata']['completed_at'] is None
    assert saved_rows(domain) == before
    assert len(restarted.list()) == len(ids)


def test_indeterminate_submitted_step_recovery_rejects_conflicting_intent(domain, monkeypatch, tmp_path):
    from app.job_queue import JobQueue
    from app.agent_dispatch_api import objective_inference_identity

    capability = 'responsibility.a02'
    task = persist(domain, [capability], state='dispatching')
    db = domain.connect()
    domain.store_inference_plan(db, task, 0, [capability])
    db.commit(); db.close()
    q = JobQueue(tmp_path / 'recovery-conflict.db')
    key, _ = objective_inference_identity(task, 0, capability)
    job = q.submit(agent='a02', prompt='fixture', idempotency_key=key,
        before_admission=lambda agent, submission_key, digest: domain.record_inference_intent(
            task, 0, capability, agent, submission_key, digest))
    db = domain.connect()
    db.execute("UPDATE objectives SET state='submitted',steps_json=? WHERE id=?",
               (json.dumps([{'capability': capability, 'state': 'indeterminate'}]), task))
    db.commit(); db.close()
    monkeypatch.setattr(domain.compute_queue_api, 'queue', q)
    assert domain.get_read_only(task, 'fixture-owner')['steps'][0]['job']['id'] == job['id']
    db = domain.connect()
    db.execute('UPDATE objective_inference_intents SET request_sha256=? WHERE task=?', ('0' * 64, task))
    db.commit(); db.close()
    before = saved_rows(domain)
    value = domain.get_read_only(task, 'fixture-owner')
    assert value['state'] == 'reconciliation_required'
    assert value['steps'][0]['receipt_recovery'] == 'UNAVAILABLE_OR_CONFLICTING'
    assert 'job' not in value['steps'][0]
    assert saved_rows(domain) == before
    assert len(q.list()) == 1

@pytest.mark.parametrize('continued', [False, True])
def test_indeterminate_dispatch_requires_reconciliation_and_blocks_next_turn(domain, monkeypatch, continued):
    steps = [{'capability': 'responsibility.a19', 'state': 'indeterminate',
              'reason': 'STEP_DISPATCH_FAILED'}]
    completed = [{'capability': 'responsibility.a18',
                  'dispatch': {'state': 'COMPLETED', 'model_backend': 'deterministic'}}]
    task_id = persist(domain, completed if continued else steps,
                      turn={'state': 'submitted', 'steps': steps} if continued else None)
    before = saved_rows(domain)
    value = domain.get_read_only(task_id, 'fixture-owner')
    assert value['state'] == 'reconciliation_required'
    metadata = value['execution_metadata']
    assert metadata['completed_at'] is None
    assert metadata['provenance']['state'] == 'OBJECTIVE_DISPATCH'
    assert metadata['revision'] == int(continued)
    monkeypatch.setattr(domain, 'dispatch_request', lambda *a, **k: pytest.fail('Unresolved work must not dispatch'))
    with pytest.raises(HTTPException) as error:
        domain.continue_objective(task_id, domain.ObjectiveRequest(objective='Continue fixture'),
                                  int(continued), 'fresh-turn', 'fixture-owner')
    assert error.value.status_code == 409
    assert saved_rows(domain) == before


@pytest.mark.parametrize('status', ['queued', 'running', 'completed', 'failed'])
def test_indeterminate_sibling_is_not_hidden_by_known_queue_state(domain, monkeypatch, status):
    task_id, job, _ = queue_fixture(domain, monkeypatch, status=status)
    db = domain.connect()
    steps = json.loads(db.execute('SELECT steps_json FROM objectives WHERE id=?', (task_id,)).fetchone()[0])
    steps.append({'capability': 'responsibility.a18', 'state': 'indeterminate'})
    db.execute('UPDATE objectives SET steps_json=? WHERE id=?', (json.dumps(steps), task_id))
    db.commit(); db.close()
    metadata = domain.get_read_only(task_id, 'fixture-owner')['execution_metadata']
    assert metadata['state'] == 'reconciliation_required'
    assert metadata['completed_at'] is None
    assert metadata['jobs'][0]['state'] == status



def test_proactive_receipt_scan_is_bounded_wraps_and_never_replays(domain, monkeypatch, tmp_path):
    from app.job_queue import JobQueue
    from app.agent_dispatch_api import objective_inference_identity

    q = JobQueue(tmp_path / 'proactive-receipts.db')
    monkeypatch.setattr(domain.compute_queue_api, 'queue', q)
    cap = 'responsibility.a02'
    tasks = [persist(domain, [cap], state='dispatching') for _ in range(3)]
    for task in tasks:
        db = domain.connect()
        domain.store_inference_plan(db, task, 0, [cap])
        db.commit(); db.close()
        key, _ = objective_inference_identity(task, 0, cap)
        q.submit(agent='a02', prompt=task, idempotency_key=key,
            before_admission=lambda agent, k, digest: domain.record_inference_intent(
                task, 0, cap, agent, k, digest))
    before = saved_rows(domain)
    monkeypatch.setattr(q, 'submit', lambda **_: pytest.fail('Reconciliation must never submit'))
    cursor = domain.reconcile_interrupted_inference_batch(limit=2)
    db = domain.connect(read_only=True)
    assert db.execute('SELECT COUNT(*) FROM objective_inference_receipts').fetchone()[0] == 2
    db.close()
    cursor = domain.reconcile_interrupted_inference_batch(cursor, limit=2)
    assert domain.reconcile_interrupted_inference_batch(cursor, limit=2) == 0
    assert domain.reconcile_interrupted_inference_batch(limit=2) > 0
    db = domain.connect(read_only=True)
    assert db.execute('SELECT COUNT(*) FROM objective_inference_receipts').fetchone()[0] == 3
    db.close()
    assert len(q.list()) == 3
    assert saved_rows(domain) == before


def test_proactive_receipt_pin_rejects_later_remapping(domain, monkeypatch, tmp_path):
    from app.job_queue import JobQueue
    from app.agent_dispatch_api import objective_inference_identity

    q = JobQueue(tmp_path / 'proactive-remap.db')
    monkeypatch.setattr(domain.compute_queue_api, 'queue', q)
    cap = 'responsibility.a02'
    task = persist(domain, [cap], state='dispatching')
    db = domain.connect()
    domain.store_inference_plan(db, task, 0, [cap])
    db.commit(); db.close()
    key, _ = objective_inference_identity(task, 0, cap)
    job = q.submit(agent='a02', prompt='original', idempotency_key=key,
        before_admission=lambda agent, k, digest: domain.record_inference_intent(
            task, 0, cap, agent, k, digest))
    assert domain.reconcile_interrupted_inference_batch() > 0
    assert domain.get_read_only(task, 'fixture-owner')['steps'][0]['job']['id'] == job['id']
    other = q.submit(agent='a02', prompt='unrelated')
    with q.connect() as db:
        db.execute('UPDATE compute_submission_keys SET job_id=? WHERE job_id=?', (other['id'], job['id']))
    before = saved_rows(domain)
    domain.reconcile_interrupted_inference_batch()
    value = domain.get_read_only(task, 'fixture-owner')
    assert value['state'] == 'reconciliation_required'
    assert value['steps'][0]['receipt_recovery'] == 'UNAVAILABLE_OR_CONFLICTING'
    assert 'job' not in value['steps'][0]
    db = domain.connect(read_only=True)
    assert db.execute('SELECT job_id FROM objective_inference_receipts').fetchone()[0] == job['id']
    db.close()
    assert saved_rows(domain) == before


def test_proactive_receipt_scan_revisits_missing_admission(domain, monkeypatch, tmp_path):
    from app.job_queue import JobQueue
    from app.agent_dispatch_api import objective_inference_identity

    q = JobQueue(tmp_path / 'proactive-missing.db')
    monkeypatch.setattr(domain.compute_queue_api, 'queue', q)
    cap = 'responsibility.a02'
    task = persist(domain, [cap], state='dispatching')
    db = domain.connect()
    domain.store_inference_plan(db, task, 0, [cap])
    db.commit(); db.close()
    key, _ = objective_inference_identity(task, 0, cap)
    def interrupted(agent, k, digest):
        domain.record_inference_intent(task, 0, cap, agent, k, digest)
        raise RuntimeError('fixture interruption before admission')
    with pytest.raises(RuntimeError, match='fixture interruption'):
        q.submit(agent='a02', prompt='fixture', idempotency_key=key, before_admission=interrupted)
    cursor = domain.reconcile_interrupted_inference_batch()
    assert cursor > 0 and domain.reconcile_interrupted_inference_batch(cursor) == 0
    assert domain.get_read_only(task, 'fixture-owner')['state'] == 'reconciliation_required'
    assert q.list() == []
    # Simulate the already-running original submitter eventually committing;
    # the scanner itself never replays or reconstructs the request.
    job = q.submit(agent='a02', prompt='fixture', idempotency_key=key)
    assert domain.reconcile_interrupted_inference_batch() > 0
    assert domain.get_read_only(task, 'fixture-owner')['steps'][0]['job']['id'] == job['id']
    assert len(q.list()) == 1


def test_recovery_rejects_job_pinned_to_another_objective_even_after_key_removal(domain, monkeypatch, tmp_path):
    from app.job_queue import JobQueue
    from app.agent_dispatch_api import objective_inference_identity

    q = JobQueue(tmp_path / 'proactive-cross-objective.db')
    monkeypatch.setattr(domain.compute_queue_api, 'queue', q)
    cap = 'responsibility.a02'
    tasks = [persist(domain, [cap], state='dispatching') for _ in range(2)]
    jobs = []
    for task in tasks:
        db = domain.connect()
        domain.store_inference_plan(db, task, 0, [cap])
        db.commit(); db.close()
        key, _ = objective_inference_identity(task, 0, cap)
        jobs.append(q.submit(agent='a02', prompt=task, idempotency_key=key,
            before_admission=lambda agent, k, digest: domain.record_inference_intent(
                task, 0, cap, agent, k, digest)))
    domain.reconcile_interrupted_inference_batch(limit=1)
    # A single surviving key can pass reverse uniqueness but must not transfer
    # an already pinned job to another objective.
    with q.connect() as db:
        db.execute('DELETE FROM compute_submission_keys WHERE job_id=?', (jobs[0]['id'],))
        db.execute('UPDATE compute_submission_keys SET job_id=? WHERE job_id=?', (jobs[0]['id'], jobs[1]['id']))
    before = saved_rows(domain)
    domain.reconcile_interrupted_inference_batch()
    value = domain.get_read_only(tasks[1], 'fixture-owner')
    assert value['state'] == 'reconciliation_required'
    assert value['steps'][0]['receipt_recovery'] == 'UNAVAILABLE_OR_CONFLICTING'
    assert 'job' not in value['steps'][0]
    db = domain.connect(read_only=True)
    assert db.execute('SELECT task,job_id FROM objective_inference_receipts').fetchall() == [(tasks[0], jobs[0]['id'])]
    db.close()
    assert len(q.list()) == 2
    assert saved_rows(domain) == before


def test_persistent_receipt_scan_resumes_and_freezes_cycle_ceiling(domain, monkeypatch, tmp_path):
    from app.job_queue import JobQueue
    from app.agent_dispatch_api import objective_inference_identity

    q = JobQueue(tmp_path / 'durable-scan.db')
    monkeypatch.setattr(domain.compute_queue_api, 'queue', q)
    cap = 'responsibility.a02'

    def add():
        task = persist(domain, [cap], state='dispatching')
        db = domain.connect()
        domain.store_inference_plan(db, task, 0, [cap])
        db.commit(); db.close()
        key, _ = objective_inference_identity(task, 0, cap)
        q.submit(agent='a02', prompt=task, idempotency_key=key,
            before_admission=lambda agent, k, digest: domain.record_inference_intent(
                task, 0, cap, agent, k, digest))
        return task

    def scan_state():
        db = domain.connect(read_only=True)
        try:
            return db.execute('SELECT cursor,ceiling,generation FROM objective_receipt_scan').fetchone()
        finally:
            db.close()

    first, second = add(), add()
    assert domain.reconcile_persistent_receipt_batch(limit=1)
    assert scan_state() == (1, 2, 1)
    third = add()
    # No cursor argument or process memory is necessary on the next invocation.
    assert domain.reconcile_persistent_receipt_batch(limit=1)
    assert scan_state() == (0, 0, 2)
    db = domain.connect(read_only=True)
    assert {row[0] for row in db.execute('SELECT task FROM objective_inference_receipts')} == {first, second}
    db.close()
    assert domain.reconcile_persistent_receipt_batch()
    assert scan_state() == (0, 0, 3)
    db = domain.connect(read_only=True)
    assert {row[0] for row in db.execute('SELECT task FROM objective_inference_receipts')} == {first, second, third}
    db.close()
    assert len(q.list()) == 3


def test_persistent_receipt_scan_losing_concurrent_checkpoint_cannot_regress(domain, monkeypatch, tmp_path):
    from app.job_queue import JobQueue
    from app.agent_dispatch_api import objective_inference_identity

    q = JobQueue(tmp_path / 'concurrent-checkpoint.db')
    monkeypatch.setattr(domain.compute_queue_api, 'queue', q)
    cap = 'responsibility.a02'
    for _ in range(3):
        task = persist(domain, [cap], state='dispatching')
        db = domain.connect()
        domain.store_inference_plan(db, task, 0, [cap])
        db.commit(); db.close()
        key, _ = objective_inference_identity(task, 0, cap)
        q.submit(agent='a02', prompt=task, idempotency_key=key,
            before_admission=lambda agent, k, digest: domain.record_inference_intent(
                task, 0, cap, agent, k, digest))
    real = domain.reconcile_interrupted_inference_batch

    def interleave(after, **kwargs):
        monkeypatch.setattr(domain, 'reconcile_interrupted_inference_batch', real)
        assert domain.reconcile_persistent_receipt_batch(limit=1)
        assert domain.reconcile_persistent_receipt_batch(limit=1)
        return real(after, **kwargs)

    monkeypatch.setattr(domain, 'reconcile_interrupted_inference_batch', interleave)
    assert domain.reconcile_persistent_receipt_batch(limit=1) is False
    db = domain.connect(read_only=True)
    assert db.execute('SELECT cursor,ceiling,generation FROM objective_receipt_scan').fetchone() == (2, 3, 2)
    db.close()
    assert domain.reconcile_persistent_receipt_batch(limit=1)
    assert len(q.list()) == 3


def test_persistent_receipt_scan_recovers_after_actual_process_exit(domain, monkeypatch, tmp_path):
    import os
    from pathlib import Path
    import subprocess
    import sys
    from app.job_queue import JobQueue
    from app.agent_dispatch_api import objective_inference_identity

    queue_path = tmp_path / 'process-receipts.db'
    q = JobQueue(queue_path)
    monkeypatch.setattr(domain.compute_queue_api, 'queue', q)
    cap = 'responsibility.a02'
    tasks = [persist(domain, [cap], state='dispatching') for _ in range(2)]
    for task in tasks:
        db = domain.connect()
        domain.store_inference_plan(db, task, 0, [cap])
        db.commit(); db.close()
        key, _ = objective_inference_identity(task, 0, cap)
        q.submit(agent='a02', prompt=task, idempotency_key=key,
            before_admission=lambda agent, k, digest: domain.record_inference_intent(
                task, 0, cap, agent, k, digest))
    original = saved_rows(domain)
    program = """
import os
import sys
from app import objective_api as domain

def forbidden(**kwargs):
    raise AssertionError('Reconciliation must not submit')
domain.compute_queue_api.queue.submit = forbidden
if sys.argv[1] == 'crash':
    real = domain.reconcile_interrupted_inference_batch
    def interrupt_after_observation(after, **kwargs):
        assert real(after, **kwargs) == 1
        os._exit(73)
    domain.reconcile_interrupted_inference_batch = interrupt_after_observation
assert domain.reconcile_persistent_receipt_batch(limit=1)
"""
    environment = {key: value for key, value in os.environ.items()
                   if not key.startswith(('ORQEVIA_', 'PRIME_'))}
    environment.update(ORQEVIA_DATA_DIR=str(tmp_path),
                       ORQEVIA_COMPUTE_QUEUE_DB=str(queue_path),
                       ORQEVIA_REGISTRY_V1_ENABLED='1',
                       PYTHONDONTWRITEBYTECODE='1')

    def run(mode, expected):
        result = subprocess.run([sys.executable, '-B', '-c', program, mode],
                                cwd=Path(__file__).resolve().parents[1], env=environment,
                                capture_output=True, text=True, timeout=45)
        assert result.returncode == expected, result.stderr[-3000:]

    def observed():
        db = domain.connect(read_only=True)
        try:
            return (db.execute('SELECT cursor,ceiling,generation FROM objective_receipt_scan').fetchone(),
                    {row[0] for row in db.execute('SELECT task FROM objective_inference_receipts')})
        finally:
            db.close()

    run('crash', 73)
    assert observed() == ((0, 2, 0), {tasks[0]})
    run('resume', 0)
    assert observed() == ((1, 2, 1), {tasks[0]})
    run('resume', 0)
    assert observed() == ((0, 0, 2), set(tasks))
    assert saved_rows(domain) == original
    assert len(q.list()) == 2
