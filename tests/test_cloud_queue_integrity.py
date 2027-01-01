import time
import pytest
from app.job_queue import JobQueue,Provider,QueuePolicy


def setup_queue(tmp_path,ceiling=1,cloud_concurrency=1):
    return JobQueue(tmp_path/'queue.db',QueuePolicy(global_concurrency=2,per_agent_concurrency=1,
        cloud_concurrency=cloud_concurrency,cloud_wait_seconds=0,
        max_job_cost_usd=1,daily_cost_ceiling_usd=ceiling))


def submit(q,agent='a02'):
    return q.submit(agent=agent,prompt='fixture',model='fixture-model',allow_cloud=True,
        data_classification='CLOUD_PERMITTED',preferred_provider='fixture-cloud',max_cost_usd=1,max_retries=2)


PROVIDER=Provider('fixture-cloud','cloud','fixture-model',0,0,2,1,1,16)


def test_running_reservation_prevents_overcommit(tmp_path):
    # Allow the second cloud candidate to reach the financial admission guard.
    q=setup_queue(tmp_path,ceiling=.00006,cloud_concurrency=2)
    first=submit(q);second=submit(q,'a17')
    claim=q.claim('one',[PROVIDER])
    assert claim['id']==first['id'] and claim['actual_cost_usd'] is None
    assert q.claim('two',[PROVIDER]) is None
    assert q.get(second['id'])['status']=='budget_blocked'


def test_default_cloud_capacity_stops_before_financial_admission(tmp_path):
    q=JobQueue(tmp_path/'default.db',QueuePolicy(global_concurrency=2,
        cloud_wait_seconds=0,daily_cost_ceiling_usd=.00006))
    first=submit(q);second=submit(q,'a17')
    assert q.policy.cloud_concurrency==1
    assert q.claim('one',[PROVIDER])['id']==first['id']
    assert q.claim('two',[PROVIDER]) is None
    assert q.get(second['id'])['status']=='queued'


def test_unknown_cancelled_charge_retains_reservation(tmp_path):
    q=setup_queue(tmp_path);job=submit(q)
    claim=q.claim('one',[PROVIDER]);q.cancel(job['id'])
    result=q.finish(job['id'],actual_cost_usd=None,input_tokens=None,output_tokens=None)
    assert result['status']=='cancelled' and result['actual_cost_usd'] is None
    assert q.metrics()['daily_spend_usd']==claim['estimated_cost_usd']


def test_cloud_lease_expiry_does_not_replay_ambiguous_call(tmp_path):
    q=setup_queue(tmp_path);job=submit(q);q.claim('one',[PROVIDER])
    with q.connect() as c:c.execute('UPDATE compute_jobs SET lease_until=? WHERE id=?',(time.time()-1,job['id']))
    assert q.recover_expired()==1
    assert q.get(job['id'])['status']=='failed'
    assert q.claim('two',[PROVIDER]) is None



def test_zero_global_budget_blocks_zero_priced_cloud_claims(tmp_path):
    provider = Provider('fixture-cloud', 'cloud', 'fixture-model', 0, 0, 2)
    for index, policy in enumerate((QueuePolicy(cloud_wait_seconds=0, max_job_cost_usd=0),
                                    QueuePolicy(cloud_wait_seconds=0, daily_cost_ceiling_usd=0))):
        q = JobQueue(tmp_path / f'zero-{index}.db', policy)
        queued = submit(q)
        assert q.claim('worker', [provider]) is None
        assert q.get(queued['id'])['status'] == 'budget_blocked'
        direct = submit(q)
        assert q.claim_direct(direct['id'], [provider]) is None
        assert q.get(direct['id'])['status'] == 'budget_blocked'
        assert q.get(direct['id'])['attempts'] == 0


def test_zero_daily_budget_denies_even_zero_estimate_inline_reservation(tmp_path):
    import pytest
    q = setup_queue(tmp_path, ceiling=0)
    provider = Provider('fixture-cloud', 'cloud', 'fixture-model', 0, 0, 2)
    with pytest.raises(ValueError, match='zero cloud cost ceiling'):
        q.reserve_cloud_chain(agent='a02', requests=[{'provider': provider, 'prompt': 'fixture', 'max_cost_usd': 1}], timeout_seconds=10, binding={'parent_task_id': 'fixture'})


def test_zero_budget_does_not_block_local_work(tmp_path):
    q = JobQueue(tmp_path / 'local.db', QueuePolicy(max_job_cost_usd=0, daily_cost_ceiling_usd=0))
    job = q.submit(agent='a02', prompt='fixture', model='fixture-model', allow_cloud=True)
    provider = Provider('fixture-local', 'local', 'fixture-model', 32768, 0, 1)
    assert q.claim('worker', [provider])['id'] == job['id']


def test_cloud_timeout_reserves_slot_and_unknown_cost_until_executor_settles(tmp_path):
    q = setup_queue(tmp_path)
    first = submit(q)
    second = submit(q, 'a17')
    claimed = q.claim('worker', [PROVIDER])
    assert claimed['id'] == first['id']
    result = q.abort(first['id'], 'EXTERNAL_EXECUTION_TIMEOUT')
    assert result['status'] == 'failed'
    assert result['cloud_inflight'] == 1
    assert result['lease_until'] == claimed['lease_until']
    assert result['actual_cost_usd'] is None
    assert q.claim('other', [PROVIDER]) is None
    assert q.get(second['id'])['status'] == 'queued'
    # A lease deadline cannot prove that a remote execution has stopped.
    with q.connect() as db:
        db.execute('UPDATE compute_jobs SET lease_until=? WHERE id=?', (time.time()-1, first['id']))
    assert q.recover_expired() == 0
    assert q.get(first['id'])['cloud_inflight'] == 1
    assert q.claim('other', [PROVIDER]) is None
    settled = q.finish(first['id'], actual_cost_usd=None, input_tokens=None, output_tokens=None)
    assert settled['status'] == 'failed'
    assert settled['error'] == 'EXTERNAL_EXECUTION_TIMEOUT'
    assert settled['cloud_inflight'] == 0
    assert settled['actual_cost_usd'] is None
    assert q.metrics()['daily_spend_usd'] == claimed['estimated_cost_usd']
    assert q.claim('other', [PROVIDER])['id'] == second['id']

@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -float("inf"), -1, True, "0", 10**400], ids=["nan", "inf", "neg_inf", "negative", "bool", "string", "overflow"])
def test_invalid_cost_cannot_bypass_admission_or_settle_as_free(tmp_path, bad):
    q = setup_queue(tmp_path)
    with pytest.raises(ValueError, match="Invalid maximum job cost"):
        q.submit(agent="a02", prompt="fixture", max_cost_usd=bad)
    job = submit(q)
    claimed = q.claim("worker", [PROVIDER])
    result = q.finish(job["id"], actual_cost_usd=bad)
    assert claimed["id"] == job["id"]
    assert result["actual_cost_usd"] is None
    assert q.metrics()["daily_spend_usd"] == claimed["estimated_cost_usd"]


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -1, True], ids=["nan", "inf", "negative", "bool"])
def test_invalid_cancelled_charge_retains_unknown_reservation(tmp_path, bad):
    q = setup_queue(tmp_path)
    job = submit(q)
    claimed = q.claim("worker", [PROVIDER])
    q.cancel(job["id"])
    settled = q.finish(job["id"], actual_cost_usd=bad)
    assert settled["status"] == "cancelled"
    assert settled["actual_cost_usd"] is None
    assert q.metrics()["daily_spend_usd"] == claimed["estimated_cost_usd"]

@pytest.mark.parametrize("raw", ["nan", "inf", "-inf", "not-a-number"])
def test_invalid_environment_budget_disables_cloud_without_disabling_local(monkeypatch, raw, tmp_path):
    monkeypatch.setenv("ORQEVIA_MAX_JOB_COST_USD", raw)
    monkeypatch.setenv("ORQEVIA_DAILY_COST_USD", raw)
    policy = QueuePolicy.from_env()
    assert policy.max_job_cost_usd == policy.daily_cost_ceiling_usd == 0
    q = JobQueue(tmp_path / "queue.db", policy)
    external = submit(q)
    assert q.claim("fixture", [PROVIDER]) is None
    assert q.get(external["id"])["status"] != "running"
    local = q.submit(agent="a04", prompt="local fixture", model="fixture-local")
    claimed = q.claim("local-fixture", [Provider("fixture-local", "local", "fixture-local", 1024, 0, 1)])
    assert claimed["id"] == local["id"]
