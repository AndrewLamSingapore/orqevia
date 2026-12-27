"""Durable queue isolation: retired cloud requests never create new ownership."""
import time
import pytest
from app.job_queue import JobQueue, Provider, QueuePolicy

LOCAL=Provider('fixture-local','local','fixture-model',32768,0,1)
CLOUD=Provider('fixture-cloud','cloud','fixture-model',0,0,2)

@pytest.mark.parametrize('legacy_amount',[0,1,1000])
def test_legacy_budget_is_inert_for_local_work_and_cannot_admit_external(tmp_path,legacy_amount):
    queue=JobQueue(tmp_path/'queue.db',QueuePolicy(max_job_cost_usd=legacy_amount,
        daily_cost_ceiling_usd=legacy_amount))
    remote=queue.submit(agent='a02',prompt='fixture',allow_cloud=True,
        preferred_provider=CLOUD.name, max_cost_usd=legacy_amount)
    assert remote['status']=='failed' and remote['error']=='EXTERNAL_PROVIDER_EXECUTION_RETIRED'
    assert queue.claim_direct(remote['id'],[CLOUD]) is None
    local=queue.submit(agent='a17',prompt='fixture',model=LOCAL.model)
    assert queue.claim('worker',[LOCAL,CLOUD])['id']==local['id']

def test_cloud_timeout_retains_historical_slot_until_executor_settles(tmp_path):
    queue=JobQueue(tmp_path/'queue.db',QueuePolicy(global_concurrency=1))
    first=queue.submit(agent='a02',prompt='historical')
    with queue.connect() as db:
        db.execute("UPDATE compute_jobs SET status='running',allow_cloud=1,cloud_inflight=1,"
            "attempts=1,provider=?,lease_until=?,estimated_cost_usd=.001 WHERE id=?",
            (CLOUD.name,time.time()+30,first['id']))
    original=queue.get(first['id'])
    result=queue.abort(first['id'],'EXTERNAL_EXECUTION_TIMEOUT')
    assert result['status']=='failed' and result['cloud_inflight']==1
    assert result['lease_until']==original['lease_until'] and result['actual_cost_usd'] is None
    local=queue.submit(agent='a17',prompt='local',model=LOCAL.model)
    assert queue.claim('other',[LOCAL,CLOUD]) is None
    with queue.connect() as db:
        db.execute('UPDATE compute_jobs SET lease_until=? WHERE id=?',(time.time()-1,first['id']))
    assert queue.recover_expired()==0
    assert queue.get(first['id'])['cloud_inflight']==1
    settled=queue.finish(first['id'],expected_attempt=1,input_tokens=None,output_tokens=None)
    assert settled['status']=='failed' and settled['error']=='EXTERNAL_EXECUTION_TIMEOUT'
    assert settled['cloud_inflight']==0 and settled['actual_cost_usd'] is None
    assert settled['estimated_cost_usd']==original['estimated_cost_usd']
    assert queue.claim('other',[LOCAL,CLOUD])['id']==local['id']
