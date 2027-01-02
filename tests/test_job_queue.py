import time
import pytest
from app.job_queue import JobQueue, Provider, QueuePolicy


LOCAL=Provider("ollama","local","fast",8192,4096,2)
CLOUD=Provider("gpu-cloud","cloud","large",131072,81920,4,1.0,2.0)

def queue(tmp_path,**kw):
    p=QueuePolicy(global_concurrency=kw.get("global",2),per_agent_concurrency=1,local_ram_mb=8192,
                  local_vram_mb=4096,cloud_wait_seconds=0,max_job_cost_usd=2,daily_cost_ceiling_usd=3)
    return JobQueue(tmp_path/"q.db",p)

def test_priority_and_agent_concurrency(tmp_path):
    q=queue(tmp_path)
    low=q.submit(agent="planner",prompt="low",priority="low")
    high=q.submit(agent="critic",prompt="high",priority="critical")
    same=q.submit(agent="critic",prompt="same agent",priority="high")
    assert low["agent"] == "a02"
    assert high["agent"] == "a26"
    assert q.claim("w1",[LOCAL])["id"]==high["id"]
    assert q.claim("w2",[LOCAL])["id"]==low["id"]
    assert q.get(same["id"])["status"]=="queued"

def test_unknown_agent_is_rejected(tmp_path):
    q=queue(tmp_path)
    try:
        q.submit(agent="free-form-unregistered-agent",prompt="work")
    except ValueError as exc:
        assert "unregistered agent identity" in str(exc)
    else:
        raise AssertionError("unregistered compute agent must fail closed")


def test_direct_local_requests_are_not_held_by_legacy_queue_admission_limits(tmp_path):
    q=queue(tmp_path,**{'global':1})
    model=Provider('ollama-deep','local','gemma3:12b',8192,0,1)
    background=q.submit(agent='a01',prompt='fixture learning',priority='background',model=model.model)
    assert q.claim_direct(background['id'],[model])['id']==background['id']
    owner=q.submit(agent='a02',prompt='fixture ordinary Owner request',priority='critical',model=model.model)
    assert q.claim_direct(owner['id'],[model])['id']==owner['id']
    same_actor=q.submit(agent='a01',prompt='fixture same actor independent request',model=model.model)
    assert q.claim_direct(same_actor['id'],[model])['id']==same_actor['id']
    assert q.claim_direct(owner['id'],[model]) is None
    # The local model server remains responsible for its configured single
    # inference. No physical model invocation occurs in this journal test.
    legacy=q.submit(agent='a04',prompt='fixture explicit legacy queued mode',model=model.model)
    assert q.claim('legacy-worker',[model]) is None
    assert q.get(legacy['id'])['status']=='queued'


def test_direct_local_routing_preserves_model_capacity_and_cloud_policy(tmp_path):
    q=queue(tmp_path,**{'global':1})
    model=Provider('ollama-deep','local','gemma3:12b',8192,0,1)
    active=q.submit(agent='a01',prompt='fixture active',model=model.model)
    q.claim_direct(active['id'],[model])
    missing=q.submit(agent='a02',prompt='fixture unavailable model',model='not-installed',allow_cloud=False)
    assert q.claim_direct(missing['id'],[model,CLOUD]) is None
    oversized=q.submit(agent='a04',prompt='fixture memory too large',model=model.model,ram_mb=8193)
    assert q.claim_direct(oversized['id'],[model]) is None
    assert q.get(missing['id'])['attempts']==q.get(oversized['id'])['attempts']==0


def test_response_format_survives_queue_restart_without_changing_old_jobs(tmp_path):
    q=queue(tmp_path)
    ordinary=q.submit(agent='a19',prompt='ordinary')
    strict=q.submit(agent='a19',prompt='object',response_format='strict_json')
    reopened=JobQueue(tmp_path/'q.db',q.policy)
    assert reopened.get(ordinary['id'])['response_format']=='text'
    assert reopened.get(strict['id'])['response_format']=='strict_json'
    with pytest.raises(ValueError,match='invalid response_format'):
        reopened.submit(agent='a19',prompt='invalid',response_format='invented')


def test_old_queue_schema_migrates_format_without_rewriting_job_content(tmp_path):
    q=queue(tmp_path)
    original=q.submit(agent='a19',prompt='unfinished source',priority='low')
    with q.connect() as c:
        c.execute('ALTER TABLE compute_jobs DROP COLUMN response_format')
    reopened=JobQueue(tmp_path/'q.db',q.policy)
    restored=reopened.get(original['id'])
    assert restored['response_format']=='text'
    assert restored['id']==original['id'] and restored['prompt']==original['prompt']
    assert restored['status']==original['status'] and restored['created_at']==original['created_at']


def test_rejected_strict_output_is_preserved_without_replay(tmp_path):
    q=queue(tmp_path)
    job=q.submit(agent='a19',prompt='object',response_format='strict_json',max_retries=2)
    assert q.claim('worker',[LOCAL])['id']==job['id']
    raw='```json\n{"wrong":true}\n```'
    failed=q.finish(job['id'],result=raw,error='STRICT_JSON_CONTRACT_FAILED',
                    retryable=False,input_tokens=2,output_tokens=3,actual_cost_usd=0)
    assert failed['status']=='failed' and failed['result']==raw
    assert failed['attempts']==1 and failed['input_tokens']==2 and failed['output_tokens']==3
    assert q.claim('worker',[LOCAL]) is None


def test_running_job_exposes_bounded_partial_result(tmp_path):
    q=queue(tmp_path)
    job=q.submit(agent='a02',prompt='stream fixture')
    q.claim('worker',[LOCAL])
    assert q.update_progress(job['id'],'partial answer') is True
    assert q.get(job['id'])['result']=='partial answer'
    assert q.finish(job['id'],result='complete answer')['result']=='complete answer'
    assert q.update_progress(job['id'],'late mutation') is False

def test_cloud_is_direct_and_only_fallback(tmp_path):
    q=queue(tmp_path)
    job=q.submit(agent="analyst",prompt="large",model="large",vram_mb=8000,allow_cloud=True,
                 data_classification="CLOUD_PERMITTED",max_cost_usd=1)
    assert job["status"]=="queued"
    assert job["approval_status"]=="not_required"
    claimed=q.claim("w",[LOCAL,CLOUD])
    assert claimed["provider"]=="gpu-cloud"
    assert claimed["route_reason"]=="local VRAM/model insufficient"

def test_operational_cancellation_is_audited(tmp_path):
    q=queue(tmp_path)
    job=q.submit(agent="research",prompt="external",external_execution=True)
    out=q.cancel(job["id"])
    assert out["status"]=="cancelled"

def test_retry_then_failure(tmp_path):
    q=queue(tmp_path)
    job=q.submit(agent="coding",prompt="work",max_retries=1)
    q.claim("w",[LOCAL]); assert q.finish(job["id"],error="boom")["status"]=="queued"
    q.claim("w",[LOCAL]); assert q.finish(job["id"],error="boom again")["status"]=="failed"

def test_job_cost_ceiling_blocks_cloud(tmp_path):
    q=queue(tmp_path)
    expensive=Provider("expensive","cloud","large",131072,81920,2,10000,10000)
    job=q.submit(agent="analyst",prompt="x"*10000,model="large",vram_mb=8000,allow_cloud=True,
                 data_classification="CLOUD_PERMITTED",max_cost_usd=.01)
    assert q.claim("w",[LOCAL,expensive]) is None
    assert q.get(job["id"])["status"]=="budget_blocked"

def test_persisted_legacy_jobs_migrate_semantically_and_retired_jobs_fail(tmp_path):
    q=queue(tmp_path)
    retired=q.submit(agent='planner',prompt='retired job',priority='critical')
    preserved=q.submit(agent='architecture',prompt='existing architecture job')
    with q.connect() as db:
        db.execute('UPDATE compute_jobs SET agent=? WHERE id=?', ('A10', retired['id']))
        db.execute('UPDATE compute_jobs SET agent=? WHERE id=?', ('A17', preserved['id']))
    claimed=q.claim('w', [LOCAL])
    assert claimed['id']==preserved['id']
    assert claimed['agent']=='a16'
    assert q.get(retired['id'])['status']=='failed'
    with q.connect() as db:
        events={r[0] for r in db.execute('SELECT event_type FROM compute_events')}
    assert {'registry_denied','registry_migrated'}.issubset(events)


def test_harness_v0_defaults_to_one_local_inference_job(monkeypatch):
    monkeypatch.delenv("ORQEVIA_QUEUE_CONCURRENCY", raising=False)
    assert QueuePolicy.from_env().global_concurrency == 1


def test_old_low_priority_job_ages_out_of_starvation(tmp_path):
    policy = QueuePolicy(
        global_concurrency=1,
        per_agent_concurrency=1,
        local_ram_mb=8192,
        local_vram_mb=4096,
        cloud_wait_seconds=0,
        starvation_interval_seconds=1,
        starvation_boost_per_interval=10,
        starvation_boost_cap=100,
        max_job_cost_usd=2,
        daily_cost_ceiling_usd=3,
    )
    q = JobQueue(tmp_path / "fair.db", policy)
    old = q.submit(agent="planner", prompt="old", priority="background")
    urgent = q.submit(agent="critic", prompt="new", priority="high")
    with q.connect() as db:
        db.execute(
            "UPDATE compute_jobs SET created_at=datetime('now','-20 seconds') WHERE id=?",
            (old["id"],),
        )
    assert q.claim("w", [LOCAL])["id"] == old["id"]
    assert q.get(urgent["id"])["status"] == "queued"


def test_aged_background_never_overtakes_owner_critical(tmp_path):
    q = queue(tmp_path, **{"global": 1})
    old = q.submit(agent="planner", prompt="old", priority="background")
    owner = q.submit(agent="critic", prompt="owner", priority="critical")
    with q.connect() as db:
        db.execute("UPDATE compute_jobs SET created_at=datetime('now','-10000 seconds') WHERE id=?",
                   (old["id"],))
    assert q.claim("owner-worker", [LOCAL])["id"] == owner["id"]


def test_owner_critical_is_visible_after_large_background_backlog(tmp_path):
    q = queue(tmp_path, **{"global": 1})
    for index in range(1001):
        q.submit(agent="planner", prompt=f"background-{index}", priority="background")
    owner = q.submit(agent="critic", prompt="owner", priority="critical")
    assert q.claim("owner-worker", [LOCAL])["id"] == owner["id"]


def test_blocked_same_agent_critical_backlog_does_not_hide_other_agent(tmp_path):
    q = queue(tmp_path)
    first = q.submit(agent="a02", prompt="first", priority="critical")
    assert q.claim("w1", [LOCAL])["id"] == first["id"]
    for index in range(1001):
        q.submit(agent="a02", prompt=f"blocked-{index}", priority="critical")
    another = q.submit(agent="a26", prompt="independent-owner-work", priority="critical")
    assert q.claim("w2", [LOCAL])["id"] == another["id"]


def test_eligible_job_after_thousand_blocked_jobs_in_same_lane(tmp_path):
    q = queue(tmp_path)
    blocked = q.submit(agent="a02", prompt="unavailable model", model="missing", priority="critical")
    eligible = q.submit(agent="a02", prompt="available model", model="fast", priority="critical")
    with q.connect() as db:
        db.executemany(
            """INSERT INTO compute_jobs
               (id,agent,prompt,priority,model_role,model,ram_mb,vram_mb,
                timeout_seconds,max_retries,max_cost_usd,allow_cloud,
                external_execution,status,approval_status,created_at,updated_at)
               SELECT ?,agent,prompt,priority,model_role,model,ram_mb,vram_mb,
                      timeout_seconds,max_retries,max_cost_usd,allow_cloud,
                      external_execution,status,approval_status,created_at,updated_at
               FROM compute_jobs WHERE id=?""",
            ((f"blocked-{index}", blocked["id"]) for index in range(1000)),
        )
        db.execute("UPDATE compute_jobs SET created_at=datetime('now','-60 seconds') WHERE model='missing'")
    assert q.claim("w", [LOCAL])["id"] == eligible["id"]


def test_mutating_earlier_rows_does_not_skip_candidate_across_fetch_boundary(tmp_path):
    q = queue(tmp_path)
    retired = q.submit(agent="a02", prompt="retired", model="missing", priority="critical")
    blocked = q.submit(agent="a02", prompt="blocked", model="missing", priority="critical")
    eligible = q.submit(agent="a02", prompt="eligible", model="fast", priority="critical")
    with q.connect() as db:
        db.executemany(
            """INSERT INTO compute_jobs
               (id,agent,prompt,priority,model_role,model,ram_mb,vram_mb,
                timeout_seconds,max_retries,max_cost_usd,allow_cloud,
                external_execution,status,approval_status,created_at,updated_at)
               SELECT ?,agent,prompt,priority,model_role,model,ram_mb,vram_mb,
                      timeout_seconds,max_retries,max_cost_usd,allow_cloud,
                      external_execution,status,approval_status,created_at,updated_at
               FROM compute_jobs WHERE id=?""",
            ((f"blocked-{index}", blocked["id"]) for index in range(999)),
        )
        db.execute("UPDATE compute_jobs SET agent='A10',created_at=datetime('now','-120 seconds') WHERE id=?",
                   (retired["id"],))
        db.execute("UPDATE compute_jobs SET created_at=datetime('now','-60 seconds') WHERE model='missing' AND id<>?",
                   (retired["id"],))
    claimed = q.claim("w", [LOCAL])
    assert claimed["id"] == eligible["id"]
    assert q.get(retired["id"])["status"] == "failed"
    assert q.get(eligible["id"])["attempts"] == 1
    q.finish(eligible["id"], result="done")
    assert q.claim("w2", [LOCAL]) is None


def test_aged_background_after_thousand_high_jobs_keeps_owner_cap(tmp_path):
    policy = QueuePolicy(global_concurrency=1, per_agent_concurrency=1,
                         local_ram_mb=8192, local_vram_mb=4096,
                         starvation_interval_seconds=1,
                         starvation_boost_per_interval=10,
                         starvation_boost_cap=100)
    q = JobQueue(tmp_path / "aged-backlog.db", policy)
    old = q.submit(agent="a01", prompt="aged", priority="background")
    high = q.submit(agent="a02", prompt="high", priority="high")
    with q.connect() as db:
        db.executemany(
            """INSERT INTO compute_jobs
               (id,agent,prompt,priority,model_role,model,ram_mb,vram_mb,
                timeout_seconds,max_retries,max_cost_usd,allow_cloud,
                external_execution,status,approval_status,created_at,updated_at)
               SELECT ?,agent,prompt,priority,model_role,model,ram_mb,vram_mb,
                      timeout_seconds,max_retries,max_cost_usd,allow_cloud,
                      external_execution,status,approval_status,created_at,updated_at
               FROM compute_jobs WHERE id=?""",
            ((f"high-{index}", high["id"]) for index in range(1000)),
        )
        db.execute("UPDATE compute_jobs SET created_at=datetime('now','-60 seconds') WHERE id=?", (old["id"],))
    assert q.claim("w", [LOCAL])["id"] == old["id"]


def test_background_reserve_keeps_one_local_slot_for_arriving_owner(tmp_path):
    policy = QueuePolicy(global_concurrency=3, per_agent_concurrency=1,
                         background_concurrency=2, local_ram_mb=8192,
                         local_vram_mb=4096)
    q = JobQueue(tmp_path / "owner-reserve.db", policy)
    backend = Provider("ollama", "local", "fast", 8192, 4096, 3)
    first = q.submit(agent="a01", prompt="background-1", priority="background")
    second = q.submit(agent="a02", prompt="background-2", priority="background")
    third = q.submit(agent="a04", prompt="background-3", priority="background")
    assert q.claim("w1", [backend])["id"] == first["id"]
    assert q.claim("w2", [backend])["id"] == second["id"]
    assert q.claim("w3", [backend]) is None
    owner = q.submit(agent="a26", prompt="owner", priority="critical")
    assert q.claim("w3", [backend])["id"] == owner["id"]
    assert q.get(third["id"])["status"] == "queued"
    q.finish(first["id"], result="done")
    assert q.claim("w1", [backend])["id"] == third["id"]


def test_background_reserve_counts_mixed_local_and_cloud_jobs(tmp_path):
    policy = QueuePolicy(global_concurrency=3, per_agent_concurrency=1,
                         background_concurrency=2, local_ram_mb=8192,
                         local_vram_mb=4096, cloud_wait_seconds=0,
                         max_job_cost_usd=2, daily_cost_ceiling_usd=3)
    q = JobQueue(tmp_path / "mixed-owner-reserve.db", policy)
    backend = Provider("ollama", "local", "fast", 8192, 4096, 3)
    providers = [backend, CLOUD]
    local = q.submit(agent="a01", prompt="local", priority="background")
    cloud = q.submit(agent="a02", prompt="cloud", priority="background",
                     model="large", vram_mb=8000, allow_cloud=True,
                     data_classification="CLOUD_PERMITTED", max_cost_usd=1)
    extra = q.submit(agent="a04", prompt="extra cloud", priority="background",
                     model="large", vram_mb=8000, allow_cloud=True,
                     data_classification="CLOUD_PERMITTED", max_cost_usd=1)
    assert q.claim("w1", providers)["id"] == local["id"]
    assert q.claim("w2", providers)["id"] == cloud["id"]
    assert q.get(cloud["id"])["provider"] == "gpu-cloud"
    assert q.claim("w3", providers) is None
    assert q.get(extra["id"])["status"] == "queued"
    owner = q.submit(agent="a26", prompt="owner", priority="critical")
    assert q.claim("w3", providers)["id"] == owner["id"]
    assert q.get(owner["id"])["provider"] == "ollama"
    q.finish(cloud["id"], result="done")
    assert q.claim("w2", providers)["id"] == extra["id"]


def test_n1_baseline_has_no_background_reserve(tmp_path):
    policy = QueuePolicy(global_concurrency=1, per_agent_concurrency=1,
                         background_concurrency=0, local_ram_mb=8192,
                         local_vram_mb=4096, cloud_wait_seconds=0,
                         max_job_cost_usd=2, daily_cost_ceiling_usd=3)
    q = JobQueue(tmp_path / "n1-reserve.db", policy)
    background = q.submit(agent="a01", prompt="cloud", priority="background",
                          model="large", vram_mb=8000, allow_cloud=True,
                          data_classification="CLOUD_PERMITTED", max_cost_usd=1)
    assert q.claim("w1", [LOCAL, CLOUD])["id"] == background["id"]
    owner = q.submit(agent="a26", prompt="owner", priority="critical")
    assert q.claim("w2", [LOCAL, CLOUD]) is None
    q.finish(background["id"], result="done")
    assert q.claim("w1", [LOCAL, CLOUD])["id"] == owner["id"]


def test_equal_timestamps_tiebreak_keeps_submission_order(tmp_path, monkeypatch):
    # The Windows clock can produce identical created_at strings for
    # back-to-back submissions. The claim ordering must fall back to
    # insertion order, never to a random UUID tie-break.
    monkeypatch.setattr("app.job_queue.utcnow", lambda: "2026-10-11T00:00:00.000000+00:00")
    policy = QueuePolicy(global_concurrency=8, per_agent_concurrency=1,
                         local_ram_mb=8192, local_vram_mb=4096)
    q = JobQueue(tmp_path / "tiebreak-order.db", policy)
    backend = Provider("ollama", "local", "fast", 8192, 4096, 8)
    agents = ("a01", "a02", "a04", "a05", "a06", "a07", "a09", "a10")
    submitted = [q.submit(agent=agent, prompt=f"tie-{agent}", priority="background")
                 for agent in agents]
    claimed = [q.claim(f"worker-{index}", [backend]) for index in range(len(agents))]
    assert [job["id"] for job in claimed] == [job["id"] for job in submitted]


def test_submission_receipt_exact_readback_survives_restart_without_replay(tmp_path):
    import hashlib
    q = queue(tmp_path)
    key = 'objective-inference:v1:fixture'
    job = q.submit(agent='a02', prompt='fixture', idempotency_key=key)
    with q.connect(read_only=True) as db:
        digest = db.execute('SELECT request_sha256 FROM compute_submission_keys WHERE agent=? AND key_sha256=?',
                            ('a02', hashlib.sha256(key.encode()).hexdigest())).fetchone()[0]
    restarted = JobQueue(q.db_path, q.policy)
    expected = {'job_id': job['id'], 'agent': 'a02', 'request_sha256': digest, 'status': 'queued'}
    assert restarted.submission_receipt(agent='a02', idempotency_key=key, request_sha256=digest) == expected
    assert restarted.submission_receipt(agent='a04', idempotency_key=key, request_sha256=digest) is None
    assert restarted.submission_receipt(agent='a02', idempotency_key='missing', request_sha256=digest) is None
    with pytest.raises(ValueError, match='binding conflict'):
        restarted.submission_receipt(agent='a02', idempotency_key=key, request_sha256='0' * 64)
    assert len(restarted.list()) == 1
    # A dangling binding must not become a successful receipt.
    with restarted.connect() as db:
        db.execute('DELETE FROM compute_jobs WHERE id=?', (job['id'],))
    with pytest.raises(ValueError, match='binding conflict'):
        restarted.submission_receipt(agent='a02', idempotency_key=key, request_sha256=digest)


def test_admission_intent_callback_precedes_commit_and_uses_actual_digest(tmp_path):
    q = queue(tmp_path)
    captured = []

    def before(agent, key, digest):
        assert q.submission_receipt(agent=agent, idempotency_key=key, request_sha256=digest) is None
        captured.append((agent, key, digest))

    job = q.submit(agent='a02', prompt='fixture', idempotency_key='intent-fixture', before_admission=before)
    agent, key, digest = captured[0]
    assert q.submission_receipt(agent=agent, idempotency_key=key, request_sha256=digest)['job_id'] == job['id']
    assert q.submit(agent='a02', prompt='fixture', idempotency_key=key)['id'] == job['id']

    def unavailable(*_):
        raise RuntimeError('intent storage unavailable')

    with pytest.raises(RuntimeError, match='intent storage unavailable'):
        q.submit(agent='a02', prompt='other fixture', idempotency_key='unavailable', before_admission=unavailable)
    assert len(q.list()) == 1


def test_submission_receipt_rejects_ambiguous_reverse_binding(tmp_path):
    q = queue(tmp_path)
    job = q.submit(agent='a02', prompt='first', idempotency_key='first-key')
    other = q.submit(agent='a02', prompt='second', idempotency_key='second-key')
    with q.connect() as c:
        first = c.execute('SELECT request_sha256 FROM compute_submission_keys WHERE job_id=?', (job['id'],)).fetchone()[0]
        second = c.execute('SELECT request_sha256 FROM compute_submission_keys WHERE job_id=?', (other['id'],)).fetchone()[0]
        c.execute('UPDATE compute_submission_keys SET job_id=? WHERE job_id=?', (job['id'], other['id']))
    for key, digest in [('first-key', first), ('second-key', second)]:
        with pytest.raises(ValueError, match='binding conflict'):
            q.submission_receipt(agent='a02', idempotency_key=key, request_sha256=digest)
    assert len(q.list()) == 2


def test_exact_submission_cancellation_precedes_late_admission(tmp_path):
    q = queue(tmp_path)
    captured = []

    def cancel_after_intent(agent, key, digest):
        captured.append((agent, key, digest))
        assert q.cancel_submission(agent=agent, idempotency_key=key, request_sha256=digest) is None

    with pytest.raises(ValueError, match="SUBMISSION_CANCELLED"):
        q.submit(agent="a02", prompt="fixture", idempotency_key="cancel-before-admission", before_admission=cancel_after_intent)
    assert not q.list()
    agent, key, digest = captured[0]
    restarted = JobQueue(q.db_path, q.policy)
    assert restarted.cancel_submission(agent=agent, idempotency_key=key, request_sha256=digest) is None
    with pytest.raises(ValueError, match="SUBMISSION_CANCELLED"):
        restarted.submit(agent=agent, prompt="fixture", idempotency_key=key)
    with pytest.raises(ValueError, match="conflicts with a cancelled request"):
        restarted.submit(agent=agent, prompt="changed", idempotency_key=key)
    with pytest.raises(ValueError, match="cancellation binding conflict"):
        restarted.cancel_submission(agent=agent, idempotency_key=key, request_sha256="0"*64)
    assert not restarted.list()
    assert restarted.submit(agent=agent, prompt="unrelated", idempotency_key="other")["status"] == "queued"


def test_exact_submission_cancellation_after_admission_retains_receipt(tmp_path):
    q = queue(tmp_path)
    captured = []
    job = q.submit(agent="a02", prompt="fixture", idempotency_key="cancel-after-admission",
                   before_admission=lambda agent,key,digest: captured.append((agent,key,digest)))
    agent, key, digest = captured[0]
    assert q.cancel_submission(agent=agent, idempotency_key=key, request_sha256=digest) == job["id"]
    assert q.cancel_submission(agent=agent, idempotency_key=key, request_sha256=digest) == job["id"]
    assert q.submission_receipt(agent=agent, idempotency_key=key, request_sha256=digest)["status"] == "cancelled"
    assert q.submit(agent=agent, prompt="fixture", idempotency_key=key)["id"] == job["id"]
    assert len(q.list()) == 1


def test_direct_recovery_scan_excludes_occupied_jobs_before_limit(tmp_path):
    q = queue(tmp_path)
    local = q.submit(agent="a02", prompt="local owner", priority="critical")
    cloud = q.submit(agent="a04", prompt="cloud owner", priority="critical")
    ready = q.submit(agent="a01", prompt="eligible", priority="low")
    with q.connect() as db:
        db.execute("UPDATE compute_jobs SET local_inflight=1 WHERE id=?", (local["id"],))
        db.execute("UPDATE compute_jobs SET cloud_inflight=1 WHERE id=?", (cloud["id"],))
    assert q.dispatchable_ids(limit=1) == [ready["id"]]
    assert len(q.list(status="queued")) == 3
    assert q.dispatchable_ids(limit=0) == []
    assert q.dispatchable_ids(limit=-1) == []
    q.settle_local(local["id"], expected_attempt=0)
    assert q.dispatchable_ids(limit=1) == [local["id"]]
    assert q.dispatchable_ids() == [local["id"], ready["id"]]

def test_coordinated_claim_binds_due_time_and_preserves_eligibility(tmp_path, monkeypatch):
    from app import home_eco
    monkeypatch.setattr(home_eco, 'resource_observation', lambda: {'admission': 'READY'})
    q = JobQueue(tmp_path / 'coordinated.db', QueuePolicy(
        coordinated=True, global_concurrency=2, local_ram_mb=8192, local_vram_mb=4096))
    future = q.submit(agent='a01', prompt='deferred', priority='critical')
    due = q.submit(agent='a02', prompt='due', priority='normal')
    with q.connect() as db:
        db.execute('UPDATE compute_jobs SET not_before=? WHERE id=?', (time.time()+3600, future['id']))
    assert q.claim('worker', [LOCAL])['id'] == due['id']
    assert q.get(future['id'])['status'] == 'queued'
    with q.connect() as db:
        db.execute('UPDATE compute_jobs SET not_before=? WHERE id=?', (time.time()-1, future['id']))
    assert q.claim('worker-2', [LOCAL])['id'] == future['id']


def _batch_requests(count=3):
    return [{'agent': 'planner', 'prompt': f'synthetic input {i}', 'max_retries': 0}
            for i in range(count)]


def test_batch_hundred_members_restart_and_replay(tmp_path):
    q = queue(tmp_path, **{'global': 1})
    jobs = _batch_requests(100)
    batch = q.submit_batch(batch_key='batch-100', jobs=jobs)
    ids = [member['job_id'] for member in batch['members']]
    assert batch['counts'] == {'queued': 100}
    assert len(set(ids)) == 100
    assert [member['member_index'] for member in batch['members']] == list(range(100))
    assert 'prompt' not in repr(batch) and 'batch-100' not in repr(batch)
    restarted = JobQueue(q.db_path, q.policy)
    assert restarted.batch_status(batch['id']) == batch
    assert restarted.list_batches()[0]['id'] == batch['id']
    assert restarted.submit_batch(batch_key='batch-100', jobs=jobs) == batch
    with pytest.raises(ValueError, match='BATCH_KEY_CONFLICT'):
        restarted.submit_batch(batch_key='batch-100', jobs=list(reversed(jobs)))
    assert len(restarted.list(limit=500)) == 100
    # Legacy unbounded direct execution must not fan out a recovered batch.
    assert restarted.dispatchable_ids(include_batches=False) == []
    if restarted.guardian is None:
        assert restarted.claim_direct(ids[0], [LOCAL]) is None
    ordinary = restarted.submit(agent='critic', prompt='Owner request', priority='critical')
    assert restarted.dispatchable_ids(include_batches=False) == [ordinary['id']]
    assert restarted.claim('worker', [LOCAL])['id'] == ordinary['id']


def test_batch_atomic_rollback_and_existing_queue_capacity(tmp_path):
    q = JobQueue(tmp_path/'q.db', QueuePolicy(coordinated=True, max_waiting_jobs=2))
    jobs = _batch_requests()
    with pytest.raises(ValueError, match='INFERENCE_QUEUE_FULL'):
        q.submit_batch(batch_key='capacity', jobs=jobs)
    assert q.list() == [] and q.list_batches() == [] and not q.wake.is_set()
    with pytest.raises(ValueError, match='unregistered agent identity'):
        q.submit_batch(batch_key='invalid', jobs=[jobs[0], {'agent': 'not-an-agent', 'prompt': 'x'}])
    assert q.list() == [] and q.list_batches() == []
    with q.connect(read_only=True) as c:
        assert c.execute('SELECT count(*) FROM compute_events').fetchone()[0] == 0
        assert c.execute('SELECT count(*) FROM compute_batch_jobs').fetchone()[0] == 0
    assert q.submit_batch(batch_key='capacity', jobs=jobs[:2])['counts'] == {'queued': 2}


def test_batch_concurrent_replay_across_queue_instances(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    q = queue(tmp_path)
    other = JobQueue(q.db_path, q.policy)
    jobs = _batch_requests(8)
    with ThreadPoolExecutor(max_workers=2) as threads:
        receipts = list(threads.map(lambda instance: instance.submit_batch(batch_key='same', jobs=jobs),
                                    [q, other]))
    assert receipts[0] == receipts[1]
    assert len(q.list()) == 8 and len(q.list_batches()) == 1


def test_batch_retry_only_terminal_failed_member_and_preserve_receipts(tmp_path):
    q = queue(tmp_path)
    batch = q.submit_batch(batch_key='retry', jobs=_batch_requests(2))
    good, bad = [member['job_id'] for member in batch['members']]
    assert q.claim('worker', [LOCAL])['id'] == good
    q.finish(good, result='retained verified-by-fixture output')
    assert q.claim('worker', [LOCAL])['id'] == bad
    q.finish(bad, error='synthetic failure', retryable=False)
    assert q.batch_status(batch['id'])['state'] == 'COMPLETED_WITH_FAILURES'
    for selection in ([bad, good], [bad, 'foreign-id']):
        with pytest.raises(ValueError, match='BATCH_JOB_NOT'):
            q.retry_batch(batch['id'], selection)
        assert len(q.list()) == 2
    after = q.retry_batch(batch['id'], [bad])
    successor = after['members'][1]['job_id']
    assert successor != bad and after['members'][1]['generation'] == 2
    assert after['members'][0]['job_id'] == good
    assert q.get(good)['result'] == 'retained verified-by-fixture output'
    assert q.get(bad)['status'] == 'failed'
    assert q.get(successor)['prompt'] == q.get(bad)['prompt']
    restarted = JobQueue(q.db_path, q.policy)
    assert restarted.retry_batch(batch['id'], [bad]) == after
    assert restarted.claim('worker', [LOCAL])['id'] == successor
    restarted.finish(successor, result='recovered')
    assert restarted.batch_status(batch['id'])['state'] == 'COMPLETED'
    assert len(restarted.list()) == 3


def test_batch_cancel_preserves_unsettled_physical_ownership(tmp_path):
    q = queue(tmp_path)
    batch = q.submit_batch(batch_key='cancel', jobs=_batch_requests(2))
    first, second = [member['job_id'] for member in batch['members']]
    # With a synthetic in-flight receipt, cancellation cannot assert cleanup.
    with q.connect() as c:
        c.execute("UPDATE compute_jobs SET status='running',local_inflight=1,attempts=1 WHERE id=?", (first,))
    cancelled = q.cancel_batch(batch['id'])
    assert cancelled['state'] == 'SETTLING'
    assert cancelled['counts'] == {'cancelled': 2}
    assert q.get(first)['local_inflight'] == 1
    assert q.get(second)['status'] == 'cancelled'
    assert q.cancel_batch(batch['id']) == cancelled
    with pytest.raises(ValueError, match='BATCH_CANCELLED'):
        q.retry_batch(batch['id'], [first])
    q.finish(first)
    assert q.batch_status(batch['id'])['state'] == 'CANCELLED'


def test_batch_rejects_unsafe_scope_and_uncertain_retry(tmp_path):
    q = queue(tmp_path)
    job = _batch_requests(1)[0]
    for changes in ({'allow_cloud': True}, {'external_execution': True},
                    {'max_cost_usd': 1}, {'data_classification': 'CLOUD_PERMITTED'},
                    {'preferred_provider': 'external'}, {'idempotency_key': 'nested'}):
        with pytest.raises(ValueError):
            q.submit_batch(batch_key='invalid', jobs=[{**job, **changes}])
    assert not q.list_batches() and not q.list()
    batch = q.submit_batch(batch_key='settlement', jobs=[job])
    job_id = batch['members'][0]['job_id']
    with q.connect() as c:
        c.execute("UPDATE compute_jobs SET status='failed',local_inflight=1,lifecycle_state='SETTLEMENT_REQUIRED' WHERE id=?",
                  (job_id,))
    assert q.batch_status(batch['id'])['state'] == 'SETTLING'
    with pytest.raises(ValueError, match='BATCH_JOB_NOT_RETRYABLE'):
        q.retry_batch(batch['id'], [job_id])
    assert len(q.list()) == 1


def test_batch_api_uses_existing_owner_authorization_and_queue(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app import compute_queue_api, open_access
    q = queue(tmp_path)
    monkeypatch.setattr(compute_queue_api, 'queue', q)
    monkeypatch.setattr(compute_queue_api, 'OUTPUT_QUEUE_MODE', 'queued')
    monkeypatch.setattr(open_access, 'enabled', lambda: False)
    monkeypatch.setenv('ORQEVIA_SPINE_TOKEN', 'synthetic-batch-owner')
    application = FastAPI()
    application.include_router(compute_queue_api.router)
    client = TestClient(application)
    base = '/api/compute-queue/batches'
    body = {'batch_key': 'fixture', 'jobs': _batch_requests(2)}
    headers = {'Authorization': 'Bearer synthetic-batch-owner'}
    assert client.post(base, json=body).status_code == 401
    assert client.get(base).status_code == 401
    assert client.post(base, headers=headers, json={**body, 'jobs': [{'agent': 'planner', 'prompt': 'x', 'allow_cloud': True}]}).status_code == 422
    assert client.post(base, headers=headers, json={**body, 'jobs': [{'agent': 'planner', 'prompt': 'x', 'idempotency_key': 'nested'}]}).status_code == 422
    accepted = client.post(base, headers=headers, json=body)
    assert accepted.status_code == 202, accepted.text
    batch = accepted.json()
    url = base + '/' + batch['id']
    assert client.get(url, headers=headers).json() == batch
    assert client.get(url).status_code == 401
    assert client.post(url+'/cancel').status_code == 401
    assert client.post(url+'/retry', json={'job_ids': [batch['members'][0]['job_id']]}).status_code == 401
    assert client.post(base, headers=headers, json={**body, 'jobs': _batch_requests(1)}).status_code == 409
    monkeypatch.setattr(compute_queue_api, 'OUTPUT_QUEUE_MODE', 'direct')
    monkeypatch.setattr(q, 'guardian', None)
    assert client.post(base, headers=headers, json=body).status_code == 409
    assert client.get(url, headers=headers).status_code == 200
    assert client.post(url+'/cancel', headers=headers).json()['state'] == 'CANCELLED'


def test_batch_existing_lease_recovery_resumes_only_interrupted_member(tmp_path):
    q = queue(tmp_path)
    jobs = _batch_requests(2)
    jobs[1]['max_retries'] = 1
    batch = q.submit_batch(batch_key='restart', jobs=jobs)
    first, second = [member['job_id'] for member in batch['members']]
    assert q.claim('worker', [LOCAL])['id'] == first
    q.finish(first, result='completed before restart')
    assert q.claim('worker', [LOCAL])['id'] == second
    with q.connect() as c:
        c.execute('UPDATE compute_jobs SET lease_until=? WHERE id=?', (time.time()-1, second))
    restarted = JobQueue(q.db_path, q.policy)
    assert restarted.recover_expired() == 1
    assert restarted.batch_status(batch['id'])['counts'] == {'completed': 1, 'queued': 1}
    assert restarted.claim('worker', [LOCAL])['id'] == second
    restarted.finish(second, result='completed after restart')
    assert restarted.batch_status(batch['id'])['state'] == 'COMPLETED'
    assert restarted.get(first)['attempts'] == 1
    assert restarted.get(first)['result'] == 'completed before restart'
    assert restarted.get(second)['attempts'] == 2


def test_queue_init_reads_schema_once_under_writer_reservation(tmp_path, monkeypatch):
    import sqlite3

    q = queue(tmp_path)
    original = q.submit(agent='a19', prompt='durable fixture')
    with q.connect() as db:
        db.execute('ALTER TABLE compute_jobs DROP COLUMN classification')
        db.execute('ALTER TABLE compute_jobs DROP COLUMN harness_envelope')
    statements = []
    original_connect = sqlite3.connect

    def traced(*args, **kwargs):
        db = original_connect(*args, **kwargs)
        db.set_trace_callback(statements.append)
        return db

    monkeypatch.setattr(sqlite3, 'connect', traced)
    reopened = JobQueue(q.db_path, q.policy)
    assert reopened.get(original['id'])['prompt'] == original['prompt']
    assert reopened.get(original['id'])['classification'] == 'R0'
    assert reopened.get(original['id'])['harness_envelope'] is None
    assert statements.count('PRAGMA table_info(compute_jobs)') == 1
    assert statements.index('BEGIN IMMEDIATE') < statements.index('PRAGMA table_info(compute_jobs)')
