"""Retired QA endpoint and durable historical cloud ownership."""
import json
import time
import uuid
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from app.job_queue import JobQueue, QueuePolicy, Provider
from app.provider_runtime import ProviderFailure
from app.hf_qa_server import execute_governed_qa, execute_governed_router_qa

@pytest.fixture
def api(monkeypatch, tmp_path):
    from app import compute_queue_api as compute
    monkeypatch.setenv('ORQEVIA_OPEN_ACCESS', '0')
    monkeypatch.setenv('ORQEVIA_SPINE_TOKEN', 'fixture-owner')
    queue = JobQueue(tmp_path / 'qa.db', QueuePolicy())
    monkeypatch.setattr(compute, 'queue', queue)
    app = FastAPI()
    app.include_router(compute.router)
    with TestClient(app) as client:
        yield client, queue

@pytest.mark.parametrize('route', ['DIRECT_HF', 'HF_ROUTER'])
def test_qa_api_preserves_auth_and_rejects_both_retired_routes(api, route):
    client, queue = api
    body = dict(agent_id='a18', task_id=str(uuid.uuid4()), provider_id='hf-fixture',
        context='Clara lives in Berkeley.', question='Where?', data_classification='CLOUD_PERMITTED', route=route)
    endpoint = '/api/compute-queue/hf/qa'
    headers = {'Authorization': 'Bearer fixture-owner'}
    assert client.post(endpoint, json=body).status_code == 401
    assert client.post(endpoint, headers=headers, json=body).status_code == 410
    for change in ({'admit': 'callback'}, {'execute_hf_router': 'callback'}, {'route': 'unknown'},
                   {'timeout_seconds': -1}, {'primary_timeout_seconds': True}, {'context': 'x'*2049}):
        assert client.post(endpoint, headers=headers, json={**body, **change}).status_code == 422
    for change in ({'context': '\ud800'}, {'timeout_seconds': float('nan')}):
        assert client.post(endpoint, headers={**headers, 'Content-Type': 'application/json'},
            content=json.dumps({**body, **change})).status_code == 422
    assert queue.list() == []

def test_server_entrypoints_authenticate_before_touching_resources(monkeypatch):
    monkeypatch.setenv('ORQEVIA_OPEN_ACCESS', '0')
    monkeypatch.setenv('ORQEVIA_SPINE_TOKEN', 'fixture-owner')
    def forbidden(*args, **kwargs):
        pytest.fail('retired route accessed a resource')
    kwargs = dict(queue=forbidden, data=forbidden, available_providers=forbidden,
        provider_id='hf-fixture', agent_id='a18', task_id='fixture',
        context='Public fixture', question='Where?', data_classification='CLOUD_PERMITTED',
        max_cost_usd=None)
    for operation in (execute_governed_qa, execute_governed_router_qa):
        with pytest.raises(HTTPException) as error:
            operation(authorization='Bearer wrong', **kwargs)
        assert error.value.status_code == 401
        with pytest.raises(ProviderFailure, match='EXTERNAL_PROVIDER_EXECUTION_RETIRED') as error:
            operation(authorization='Bearer fixture-owner', **kwargs)
        assert error.value.pre_execution

@pytest.mark.parametrize('cancelled', [False, True])
def test_lease_expiry_and_cancellation_preserve_historical_ownership(tmp_path, cancelled):
    policy = QueuePolicy(global_concurrency=1, cloud_concurrency=1)
    q = JobQueue(tmp_path / 'historical.db', policy)
    first = q.submit(agent='a18', prompt='Historical fixture')
    with q.connect() as db:
        db.execute("UPDATE compute_jobs SET status='running', allow_cloud=1, cloud_inflight=1,"
            " attempts=1, provider='hf-historical', lease_until=?, actual_cost_usd=.001 WHERE id=?",
            (time.time() - 1, first['id']))
    if cancelled:
        q.cancel(first['id'])
    q.recover_expired()
    observer = JobQueue(q.db_path, policy)
    row = observer.get(first['id'])
    assert row['status'] == ('cancelled' if cancelled else 'failed')
    assert row['cloud_inflight'] == 1 and row['actual_cost_usd'] == .001
    local = Provider('ollama-fast', 'local', 'local/model', 32768, 0, 1)
    second = observer.submit(agent='a20', prompt='Local fixture')
    assert observer.claim('second', [local]) is None
    q.finish(first['id'], error='CANCELLED' if cancelled else 'PROVIDER_TIMEOUT',
        expected_attempt=1, retryable=False)
    assert q.get(first['id'])['cloud_inflight'] == 0
    assert q.get(first['id'])['actual_cost_usd'] == .001
    assert observer.claim('second', [local])['id'] == second['id']

def test_historical_cloud_capacity_setting_is_bounded(monkeypatch):
    monkeypatch.setenv('ORQEVIA_CLOUD_REQUEST_CAPACITY', '100')
    assert QueuePolicy.from_env().cloud_concurrency == 4
    monkeypatch.setenv('ORQEVIA_CLOUD_REQUEST_CAPACITY', 'invalid')
    assert QueuePolicy.from_env().cloud_concurrency == 1

@pytest.mark.parametrize('legacy_provider', [None, 'ollama-fast'])
def test_legacy_unknown_dispatch_retains_cloud_slot_despite_local_name_collision(tmp_path, legacy_provider):
    policy = QueuePolicy(global_concurrency=1)
    q = JobQueue(tmp_path / 'legacy.db', policy)
    cloud_provider = Provider('hf', 'cloud', 'fixture/model:provider', 0, 0, 2)
    local_provider = Provider('ollama-fast', 'local', 'local/model', 32768, 0, 2)
    first = q.submit(agent='a18', prompt='historic fixture')
    with q.connect() as db:
        # Recreate a historical attempt; do not dispatch an external request.
        db.execute("""UPDATE compute_jobs SET status='running',allow_cloud=1,attempts=1,
            provider=?,actual_cost_usd=.001 WHERE id=?""", (legacy_provider, first['id']))
        db.execute('DROP INDEX IF EXISTS idx_compute_occupancy')
        db.execute('DROP INDEX IF EXISTS idx_compute_retired_pending')
        db.execute('ALTER TABLE compute_jobs DROP COLUMN cloud_inflight')
    observer = JobQueue(q.db_path, policy)
    with observer.connect() as db:
        indexes = {row['name'] for row in db.execute('PRAGMA index_list(compute_jobs)') if row['partial']}
        assert {'idx_compute_occupancy', 'idx_compute_retired_pending'} <= indexes
    assert observer.get(first['id'])['cloud_inflight'] == 1
    observer.cancel(first['id'])
    second = observer.submit(agent='a20', prompt='local')
    denied = observer.submit(agent='a20', prompt='external', allow_cloud=True)
    assert denied['status'] == 'failed' and denied['error'] == 'EXTERNAL_PROVIDER_EXECUTION_RETIRED'
    assert observer.claim('second', [local_provider, cloud_provider]) is None
    assert observer.get(second['id'])['status'] == 'queued'
    assert observer.get(first['id'])['actual_cost_usd'] == .001
    observer.finish(first['id'], expected_attempt=1)
    assert observer.get(first['id'])['actual_cost_usd'] == .001
    assert observer.claim('second', [local_provider, cloud_provider])['id'] == second['id']
