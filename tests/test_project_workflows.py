from decimal import Decimal
from hashlib import sha256

import pytest

from app import project_workflows
from app.project_workflows import (
    FinancialInputs,
    ProjectWorkflowRequest,
    ProjectWorkflowService,
    ProjectWorkflowStore,
    ScenarioParameters,
    calculate_financials,
    load_template,
    _prior_context,
)


INPUTS = FinancialInputs(
    revenue=50000,
    rent=8000,
    salaries=18000,
    inventory=12000,
    utilities=2000,
    marketing=3000,
    other_expenses=2000,
)


class CompletedQueue:
    def __init__(self):
        self.jobs = {}
        self.bindings = {}
        self.cancelled_bindings = {}
        self.payloads = []

    def submit(self, **kwargs):
        import uuid
        from hashlib import sha256

        callback = kwargs.pop("before_admission")
        agent, key = kwargs["agent"], kwargs["idempotency_key"]
        digest = sha256(project_workflows.canonical_json(kwargs).encode()).hexdigest()
        callback(agent, key, digest)
        identity = (agent, key)
        if identity in self.bindings:
            prior_digest, job_id = self.bindings[identity]
            assert digest == prior_digest
            return self.jobs[job_id]
        if identity in self.cancelled_bindings:
            assert digest == self.cancelled_bindings[identity]
            raise ValueError("SUBMISSION_CANCELLED")
        self.payloads.append(dict(kwargs))
        job_id = str(uuid.uuid4())
        self.bindings[identity] = (digest, job_id)
        job = {
            "id": job_id,
            "agent": kwargs["agent"],
            "status": "completed",
            "result": f"completed contribution from {kwargs['agent']}",
            "provider": "test-local",
            "model": kwargs.get("model") or "test-model",
            "started_at": "2026-10-20T00:00:00+00:00",
            "completed_at": "2026-10-20T00:00:01+00:00",
            "input_tokens": 10,
            "output_tokens": 5,
            "error": "",
        }
        self.jobs[job_id] = job
        return job

    def submission_receipt(self, *, agent, idempotency_key, request_sha256):
        binding = self.bindings.get((agent, idempotency_key))
        if binding is None:
            return None
        digest, job_id = binding
        assert digest == request_sha256
        return {"job_id": job_id, "agent": agent, "request_sha256": digest,
                "status": self.jobs[job_id]["status"]}

    def cancel_submission(self, *, agent, idempotency_key, request_sha256):
        identity = (agent, idempotency_key)
        receipt = self.submission_receipt(agent=agent, idempotency_key=idempotency_key,
                                          request_sha256=request_sha256)
        prior = self.cancelled_bindings.setdefault(identity, request_sha256)
        assert prior == request_sha256
        if receipt is not None:
            self.cancel(receipt["job_id"])
            return receipt["job_id"]
        return None

    def get(self, job_id):
        return self.jobs[job_id]

    def cancel(self, job_id):
        self.jobs[job_id]["status"] = "cancelled"
        return self.jobs[job_id]


def test_template_has_exactly_one_task_per_registered_agent():
    template = load_template()
    assert len(template["tasks"]) == 21
    assert len({item["agent_id"] for item in template["tasks"]}) == 21


@pytest.mark.parametrize("value,expected", [
    ("0.005", 0.01), ("-0.005", -0.01), ("1.234", 1.23),
    ("1.235", 1.24), ("-1.235", -1.24), ("0", 0.0),
])
def test_consistent_half_up_rounding_for_money_and_percentage(value, expected):
    assert project_workflows._money is project_workflows._percent
    assert project_workflows._money(Decimal(value)) == expected
    assert project_workflows._percent(Decimal(value)) == expected


def test_financial_calculation_is_reproducible():
    result = calculate_financials(INPUTS, ScenarioParameters())
    assert Decimal(str(result["baseline"]["total_expenses"])) == Decimal("45000")
    assert Decimal(str(result["baseline"]["monthly_profit"])) == Decimal("5000")
    assert Decimal(str(result["baseline"]["net_margin_percent"])) == Decimal("10")
    assert result["ranking"] == ["S3", "S2", "S1"]
    scenarios = {item["scenario_id"]: item for item in result["scenarios"]}
    assert scenarios["S1"]["monthly_profit"] == 6200
    assert scenarios["S2"]["monthly_profit"] == 7440
    assert scenarios["S3"]["monthly_profit"] == 8736


@pytest.mark.parametrize("parameters,expected", [
    (ScenarioParameters(), "S3"),
    (ScenarioParameters(inventory_reduction_percent=10, marketing_increase_percent=100, revenue_lift_percent=0), "S1"),
    (ScenarioParameters(inventory_reduction_percent=0, marketing_increase_percent=20, revenue_lift_percent=8), "S2"),
    (ScenarioParameters(inventory_reduction_percent=0, marketing_increase_percent=100, revenue_lift_percent=0), "BASELINE"),
    (ScenarioParameters(inventory_reduction_percent=0, marketing_increase_percent=0, revenue_lift_percent=0), "BASELINE"),
])
def test_recommendation_follows_calculated_outcome_and_report_currency(parameters, expected):
    result = calculate_financials(INPUTS, parameters, currency="USD")
    recommendation = result["recommendation"]
    assert recommendation["priority"] == expected
    if expected == "BASELINE":
        assert recommendation["monthly_profit"] == result["baseline"]["monthly_profit"]
    else:
        assert result["ranking"][0] == expected
        assert recommendation["monthly_profit"] == max(item["monthly_profit"] for item in result["scenarios"])
    request = ProjectWorkflowRequest(project_key="USD-TEST", title="Financial scenario",
        idempotency_key="currency-test", inputs=INPUTS, scenarios=parameters, currency="USD")
    report = ProjectWorkflowService._report(None, {"project_key": request.project_key,
        "title": request.title, "template_id": request.template_id, "run_id": "fixture"},
        request, result, [], [])
    assert "SGD" not in report
    assert recommendation["label"] in report and recommendation["rationale"] in report
    assert f"option is **{expected}**" in report
    assert "Prioritize **S3**" not in report


def test_review_context_is_compressed_and_release_gate_is_fast():
    template = load_template()
    roles = {item["agent_id"]: item["model_role"] for item in template["tasks"]}
    assert roles["a26"] == "deep"
    assert roles["a29"] == "fast"
    tasks = [
        {
            "agent_id": f"a{index:02d}",
            "phase": 1,
            "status": "completed",
            "result_sha256": f"hash-{index}",
            "result": "# " + ("long analysis " * 200),
        }
        for index in range(1, 20)
    ] + [
        {
            "agent_id": "a26",
            "phase": 2,
            "status": "completed",
            "result_sha256": "review-hash",
            "result": "PASS with one caveat " * 100,
        }
    ]
    context = _prior_context(tasks, 3)
    assert len(context) <= 6500
    assert "review-hash" in context
    assert "hash-1" not in context


def test_workflow_store_is_idempotent(tmp_path):
    store = ProjectWorkflowStore(tmp_path / "workflow.db")
    request = ProjectWorkflowRequest(
        project_key="ORQ-T1",
        title="Test business analysis",
        idempotency_key="test-run-0001",
        inputs=INPUTS,
    )
    template = load_template()
    financials = calculate_financials(INPUTS, ScenarioParameters())
    first = store.create(request, actor="owner", template=template, financials=financials)
    second = store.create(request, actor="owner", template=template, financials=financials)
    assert first["run_id"] == second["run_id"]
    assert len(store.tasks(first["run_id"])) == 21
    for changed in (
        request.model_copy(update={"title": "Changed business analysis"}),
        request.model_copy(update={"project_key": "ORQ-T2"}),
        request.model_copy(update={"inputs": INPUTS.model_copy(update={"revenue": 51000})}),
        request.model_copy(update={"currency": "USD"}),
        request.model_copy(update={"scenarios": ScenarioParameters(revenue_lift_percent=9)}),
    ):
        with pytest.raises(ValueError, match="idempotency key already bound"):
            store.create(changed, actor="owner", template=template, financials=financials)
    unchanged = store.create(request, actor="owner", template=template, financials=financials)
    assert unchanged["run_id"] == first["run_id"]
    assert unchanged["inputs_json"] == first["inputs_json"]
    assert len(store.tasks(first["run_id"])) == 21

    other_actor = store.create(request, actor="other-owner", template=template, financials=financials)
    assert other_actor["run_id"] != first["run_id"]


def test_direct_task_assignments_preserve_partial_history_without_reporting_parents(tmp_path, monkeypatch):
    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ORQEVIA_MEMORY_DB", str(tmp_path / "agent-memory.db"))
    store = ProjectWorkflowStore(tmp_path / "workflow.db")
    service = ProjectWorkflowService(store=store)
    request = ProjectWorkflowRequest(
        project_key="ORQ-DIRECT",
        title="Direct task assignment recovery",
        idempotency_key="test-direct-0001",
        inputs=INPUTS,
    )
    run = store.create(
        request,
        actor="owner",
        template=service.template,
        financials=calculate_financials(INPUTS, ScenarioParameters()),
    )
    run_id = run["run_id"]
    tasks = store.task_progress(run_id)
    monkeypatch.setattr(project_workflows, "agent_record", lambda actor: {"id": actor})
    actual_tasks = store.task_progress
    monkeypatch.setattr(store, "task_progress", lambda _: tasks[:1])
    service._create_handoffs(run_id)
    preserved = store.handoffs(run_id)[0]
    monkeypatch.setattr(store, "task_progress", actual_tasks)
    service._create_handoffs(run_id)
    service._create_handoffs(run_id)
    assignments = store.handoffs(run_id)
    assert len(assignments) == len(tasks)
    assert preserved in assignments
    assert len({row["task_id"] for row in assignments}) == len(tasks)
    assert all(row["source_agent"] == "workflow:" + run_id for row in assignments)
    assert all(row["status"] == "DIRECT_TASK_ASSIGNMENT" and row["allowed"] for row in assignments)


def test_project_task_point_reads_preserve_run_scope_and_predecessor_order(tmp_path, monkeypatch):
    store = ProjectWorkflowStore(tmp_path / "workflow.db")
    request = ProjectWorkflowRequest(
        project_key="ORQ-POINT", title="Point read regression",
        idempotency_key="point-read-0001", inputs=INPUTS,
    )
    template = load_template()
    financials = calculate_financials(INPUTS, ScenarioParameters())
    first = store.create(request, actor="owner", template=template, financials=financials)
    second = store.create(request, actor="other", template=template, financials=financials)
    run_id = first["run_id"]
    rows = store.tasks(run_id)
    with store.transaction() as db:
        db.execute("UPDATE project_tasks SET status='completed',result='fixture result' "
                   "WHERE run_id=? AND task_id=?", (run_id, rows[0]["task_id"]))
    rows = store.tasks(run_id)
    monkeypatch.setattr(store, "tasks", lambda *_: pytest.fail("point read scanned full tasks"))
    for row in rows:
        assert store.task(run_id, row["task_id"]) == row
    assert store.task(second["run_id"], rows[0]["task_id"])["status"] == "pending"
    assert store.predecessor_statuses(run_id, 1) == []
    for phase in (2, 3):
        assert store.predecessor_statuses(run_id, phase) == [
            {"task_id": row["task_id"], "status": row["status"]}
            for row in rows if row["phase"] < phase
        ]
    with pytest.raises(KeyError):
        store.task(run_id, "missing")


def test_worker_executes_all_agents_and_marks_restart_verified(tmp_path, monkeypatch):
    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ORQEVIA_MEMORY_DB", str(tmp_path / "agent-memory.db"))
    fake = CompletedQueue()
    monkeypatch.setattr(project_workflows, "_live_queue", lambda: fake)
    store = ProjectWorkflowStore(tmp_path / "workflow.db")
    service = ProjectWorkflowService(store=store)
    request = ProjectWorkflowRequest(
        project_key="ORQ-T2",
        title="Executable workflow test",
        idempotency_key="test-run-0002",
        inputs=INPUTS,
    )
    run = store.create(
        request,
        actor="owner",
        template=service.template,
        financials=calculate_financials(INPUTS, ScenarioParameters()),
    )
    # Recompute at a deliberately different time from the recorded calculation.
    # Provenance timestamps must not affect the financial decision gate.
    with store.transaction() as db:
        import json
        financials = json.loads(store.run(run["run_id"])["financials_json"])
        financials["generated_at"] = "2000-01-01T00:00:00+00:00"
        db.execute("UPDATE project_runs SET financials_json=? WHERE run_id=?",
                   (json.dumps(financials), run["run_id"]))
    original_report = service._report

    def report_during_finalization(*args):
        assert service.cancel(run["run_id"])["state"] == "FINALIZING"
        assert not store.run(run["run_id"])["cancel_requested"]
        return original_report(*args)

    monkeypatch.setattr(service, "_report", report_during_finalization)
    full_reads = []
    original_tasks = store.tasks

    def observe_tasks(run_id):
        full_reads.append(run_id)
        return original_tasks(run_id)

    monkeypatch.setattr(store, "tasks", observe_tasks)
    original_finalize = service._finalize
    original_record = project_workflows.agent_record
    agent_reads = []

    def observe_record(agent_id):
        agent_reads.append(agent_id)
        return original_record(agent_id)

    def observe_finalize(run_id):
        with monkeypatch.context() as scope:
            scope.setattr(project_workflows, "agent_record", observe_record)
            return original_finalize(run_id)

    monkeypatch.setattr(service, "_finalize", observe_finalize)
    service._advance(run["run_id"])
    assert sorted(agent_reads) == sorted(task["agent_id"] for task in original_tasks(run["run_id"]))
    # The 21-agent fixture must not reread all 21 full rows for every task.
    assert len(full_reads) < 21

    status = service.status(run["run_id"])
    assert status["state"] == "AWAITING_RESTART_VERIFICATION"
    assert sum(event["event"] == "workflow_finalizing" for event in store.events(run["run_id"])) == 1
    assert status["summary"]["completed"] == 21
    assert status["summary"]["handoffs"] == 21
    assert len(status["artifacts"]) == 6
    for item in status["artifacts"]:
        data = service.artifact_path(run["run_id"], item["name"]).read_bytes()
        assert item["sha256"] == sha256(data).hexdigest()
        assert item["bytes"] == len(data)
        assert item["media_type"] == ("text/markdown" if item["name"].endswith(".md") else "application/json")
    memory = project_workflows.MemoryStore(str(tmp_path / "agent-memory.db"))
    run_key = f"project.ORQ-T2.run.{run['run_id']}.decision"
    assert memory.get("semantic", run_key) is None
    assert memory.get("semantic", "project.ORQ-T2.decision") is None
    staged = memory.get_staged_project_decision(run["run_id"])
    assert staged["record"]["run_id"] == run["run_id"]
    assert not memory.search(run["run_id"])
    with pytest.raises(ValueError, match="different backend process instance"):
        service.verify_restart(
            run["run_id"],
            before="2026-10-20T00:00:00+00:00",
            after="2026-10-20T00:01:00+00:00",
        )
    assert service.status(run["run_id"]) == status
    # Deterministic simulated process change, not an actual host restart.
    monkeypatch.setattr(project_workflows, "_process_instance", lambda: "fixture-second-process")
    artifact = service.artifact_path(run["run_id"], "ORQ-T2-results.json")
    original = artifact.read_bytes()
    artifact.write_bytes(original + b" ")
    with pytest.raises(ValueError, match="artifact integrity"):
        service.verify_restart(run["run_id"])
    artifact.write_bytes(original)
    # A failure during the registration transaction must leave the original
    # evidence readable, even if promotion and new artifact staging succeeded.
    originals = {item["name"]: service.artifact_path(run["run_id"], item["name"]).read_bytes()
                 for item in status["artifacts"]}
    real_event = store.event

    def interrupt_publication(db, run_id, event, *args, **kwargs):
        if event == "restart_verification":
            raise RuntimeError("fixture registration interruption")
        return real_event(db, run_id, event, *args, **kwargs)

    monkeypatch.setattr(store, "event", interrupt_publication)
    with pytest.raises(RuntimeError, match="fixture registration interruption"):
        service.verify_restart(run["run_id"])
    assert service.status(run["run_id"]) == status
    assert all(service.artifact_path(run["run_id"], name).read_bytes() == data
               for name, data in originals.items())
    first_promotion = memory.get("semantic", run_key)
    assert first_promotion is not None
    monkeypatch.setattr(store, "event", real_event)
    verified = service.verify_restart(
        run["run_id"],
        before="2026-10-20T00:00:00+00:00",
        after="2026-10-20T00:01:00+00:00",
    )
    assert service.verify_restart(run["run_id"]) == verified
    assert verified["state"] == "COMPLETED"
    assert len(verified["artifacts"]) == 6
    for item in verified["artifacts"]:
        data = service.artifact_path(run["run_id"], item["name"]).read_bytes()
        assert item["sha256"] == sha256(data).hexdigest()
        assert item["bytes"] == len(data)
        assert item["media_type"] == ("text/markdown" if item["name"].endswith(".md") else "application/json")
    qualified = memory.get("semantic", run_key)
    assert qualified["value"]["record"] == staged["record"]
    assert qualified == first_promotion
    assert sum(event["event"] == "restart_verification" for event in store.events(run["run_id"])) == 1
    assert qualified["value"]["governance"]["qualification"] == "different_backend_process_readback"
    assert memory.get("semantic", "project.ORQ-T2.decision") is None
    verification = next(item for item in verified["artifacts"] if item["name"].endswith("verification.md"))
    path = service.artifact_path(run["run_id"], verification["name"])
    assert "**Verdict:** **PASS**" in path.read_text(encoding="utf-8")


def test_workflow_rejects_unknown_template():
    try:
        ProjectWorkflowRequest(
            template_id="arbitrary.prompt.v1",
            project_key="ORQ-T3",
            title="Invalid template",
            idempotency_key="test-run-0003",
            inputs=INPUTS,
        )
    except ValueError:
        return
    raise AssertionError("unknown workflow template must be rejected")


def test_settled_workflow_cancellation_preserves_state_and_evidence(tmp_path, monkeypatch):
    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path))
    store = ProjectWorkflowStore(tmp_path / "workflow.db")
    service = ProjectWorkflowService(store=store)
    request = ProjectWorkflowRequest(
        project_key="ORQ-CANCEL",
        title="Cancellation integrity test",
        idempotency_key="test-cancel-settled-01",
        inputs=INPUTS,
    )
    run_id = store.create(
        request, actor="owner", template=service.template,
        financials=calculate_financials(INPUTS, ScenarioParameters()),
    )["run_id"]

    def unexpected_queue():
        raise AssertionError("settled cancellation must not touch the queue")

    monkeypatch.setattr(project_workflows, "_live_queue", unexpected_queue)
    for state in ("COMPLETED", "FAILED", "CANCELLED", "PARTIAL", "AWAITING_RESTART_VERIFICATION"):
        with store.transaction() as db:
            db.execute("UPDATE project_runs SET state=? WHERE run_id=?", (state, run_id))
        before = store.run(run_id)
        events = store.events(run_id)
        assert service.cancel(run_id)["state"] == state
        service._advance(run_id)
        assert store.run(run_id) == before
        assert store.events(run_id) == events


def test_restart_recovers_cancellation_without_requeueing_jobs(tmp_path, monkeypatch):
    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path))
    store = ProjectWorkflowStore(tmp_path / "workflow.db")
    service = ProjectWorkflowService(store=store)
    request = ProjectWorkflowRequest(
        project_key="ORQ-RECOVER",
        title="Interrupted cancellation test",
        idempotency_key="test-cancel-recovery-01",
        inputs=INPUTS,
    )
    run_id = store.create(
        request, actor="owner", template=service.template,
        financials=calculate_financials(INPUTS, ScenarioParameters()),
    )["run_id"]
    fake = CompletedQueue()
    monkeypatch.setattr(project_workflows, "_live_queue", lambda: fake)
    task_ids = [task["task_id"] for task in store.tasks(run_id)]
    fake.jobs["fixture-active"] = {"status": "running"}
    with store.transaction() as db:
        db.execute(
            "UPDATE project_tasks SET status='running',queue_job_id=? WHERE run_id=? AND task_id=?",
            ("fixture-active", run_id, task_ids[0]),
        )
        db.execute(
            "UPDATE project_tasks SET status='retry_wait' WHERE run_id=? AND task_id=?",
            (run_id, task_ids[1]),
        )
    assert service.cancel(run_id)["state"] == "CANCELLING"
    events = store.events(run_id)
    assert service.cancel(run_id)["state"] == "CANCELLING"
    assert store.events(run_id) == events
    # Simulate restart without launching a real worker or requeueing cancelled jobs.
    monkeypatch.setattr(service, "start", service._advance)
    assert service.recover_pending() == [run_id]
    assert service.status(run_id)["state"] == "CANCELLED"
    assert all(task["status"] == "cancelled" for task in store.tasks(run_id))
    assert fake.jobs["fixture-active"]["status"] == "cancelled"
    assert not store.handoffs(run_id)
    assert service.recover_pending() == []


def test_cancellation_during_queue_acceptance_preserves_job_for_recovery(tmp_path, monkeypatch):
    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path))
    store = ProjectWorkflowStore(tmp_path / "workflow.db")
    service = ProjectWorkflowService(store=store)
    request = ProjectWorkflowRequest(
        project_key="ORQ-DISPATCH",
        title="Cancellation during dispatch",
        idempotency_key="test-cancel-dispatch-01",
        inputs=INPUTS,
    )
    run_id = store.create(
        request, actor="owner", template=service.template,
        financials=calculate_financials(INPUTS, ScenarioParameters()),
    )["run_id"]

    class CancellingQueue(CompletedQueue):
        def submit(self, **kwargs):
            job = super().submit(**kwargs)
            job["status"] = "running"
            assert service.cancel(run_id)["state"] == "CANCELLING"
            return job

    fake = CancellingQueue()
    monkeypatch.setattr(project_workflows, "_live_queue", lambda: fake)
    monkeypatch.setattr(service, "_prompt_for_task", lambda *_: "fixture")
    tasks = store.tasks(run_id)
    service._submit(run_id, tasks[0], 1)
    persisted = next(task for task in store.tasks(run_id) if task["task_id"] == tasks[0]["task_id"])
    assert persisted["queue_job_id"] in fake.jobs
    assert fake.jobs[persisted["queue_job_id"]]["status"] == "cancelled"
    service._submit(run_id, tasks[1], 1)
    assert len(fake.jobs) == 1
    service._advance(run_id)
    assert service.status(run_id)["state"] == "CANCELLED"
    assert all(task["status"] == "cancelled" for task in store.tasks(run_id))


def test_finalization_boundary_recovery_and_cancellation_precedence(tmp_path, monkeypatch):
    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path))
    store = ProjectWorkflowStore(tmp_path / "workflow.db")
    service = ProjectWorkflowService(store=store)
    request = ProjectWorkflowRequest(
        project_key="ORQ-FINAL",
        title="Finalization recovery boundary",
        idempotency_key="test-final-boundary-01",
        inputs=INPUTS,
    )
    run_id = store.create(
        request, actor="owner", template=service.template,
        financials=calculate_financials(INPUTS, ScenarioParameters()),
    )["run_id"]
    service._finalize(run_id)
    assert store.run(run_id)["state"] == "QUEUED"
    fake = CompletedQueue()
    monkeypatch.setattr(project_workflows, "_live_queue", lambda: fake)
    assert service.cancel(run_id)["state"] == "CANCELLING"
    service._finalize(run_id)
    assert store.run(run_id)["state"] == "CANCELLED"
    assert not store.artifacts(run_id)

    second = store.create(
        request.model_copy(update={"idempotency_key": "test-final-boundary-02"}),
        actor="owner", template=service.template,
        financials=calculate_financials(INPUTS, ScenarioParameters()),
    )["run_id"]
    with store.transaction() as db:
        db.execute("UPDATE project_runs SET state='FINALIZING' WHERE run_id=?", (second,))
        db.execute("UPDATE project_tasks SET status='completed' WHERE run_id=?", (second,))
    resumed = []
    monkeypatch.setattr(service, "_finalize", resumed.append)
    monkeypatch.setattr(service, "start", service._advance)
    assert service.recover_pending() == [second]
    assert resumed == [second]
    assert not fake.jobs
    assert not store.handoffs(second)


def test_permanent_upstream_failure_blocks_dependents_and_finishes(tmp_path, monkeypatch):
    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ORQEVIA_MEMORY_DB", str(tmp_path / "agent-memory.db"))
    store = ProjectWorkflowStore(tmp_path / "workflow.db")
    service = ProjectWorkflowService(store=store)
    request = ProjectWorkflowRequest(
        project_key="ORQ-BLOCK",
        title="Failed upstream dependency recovery",
        idempotency_key="test-upstream-block-01",
        inputs=INPUTS,
    )
    # Freeze the synthetic retry limit at creation, rather than corrupting
    # an already persisted execution plan.
    from copy import deepcopy
    template = deepcopy(service.template)
    for task in template["tasks"]:
        task["max_attempts"] = 1
    template["_sha256"] = sha256(project_workflows.canonical_json(
        {key: value for key, value in template.items() if key != "_sha256"}).encode()).hexdigest()
    run_id = store.create(
        request, actor="owner", template=template,
        financials=calculate_financials(INPUTS, ScenarioParameters()),
    )["run_id"]

    class OneFailureQueue(CompletedQueue):
        def submit(self, **kwargs):
            job = super().submit(**kwargs)
            if kwargs["agent"] == "a01":
                job["status"] = "failed"
                job["error"] = "fixture permanent failure"
            return job

    memory = project_workflows.MemoryStore(str(tmp_path / "agent-memory.db"))
    key = "project.ORQ-BLOCK.decision"
    memory.put_governed(memory_class="semantic", key=key, value={"decision": "prior qualified result"}, authority="owner")
    prior = memory.get("semantic", key)
    fake = OneFailureQueue()
    monkeypatch.setattr(project_workflows, "_live_queue", lambda: fake)
    cycles = []

    def bounded_sleep(_seconds):
        cycles.append(1)
        assert len(cycles) <= 5, "workflow failed to settle"

    monkeypatch.setattr(project_workflows.time, "sleep", bounded_sleep)
    service._advance(run_id)
    result = service.status(run_id)
    assert result["state"] == "FAILED"
    tasks = {task["agent_id"]: task for task in result["tasks"]}
    assert tasks["a01"]["status"] == "failed"
    assert tasks["a26"]["status"] == tasks["a29"]["status"] == "blocked"
    assert tasks["a26"]["error"] == tasks["a29"]["error"] == "UPSTREAM_TASK_FAILED"
    assert all(task["status"] == "completed" for agent, task in tasks.items() if agent not in {"a01", "a26", "a29"})
    assert len(fake.jobs) == 19
    assert memory.get("semantic", key) == prior
    import json
    evidence = json.loads(service.artifact_path(run_id, "ORQ-BLOCK-memory-test.json").read_text(encoding="utf-8"))
    assert evidence["status"] == "SKIPPED_UNQUALIFIED_WORKFLOW"
    assert evidence["expected_record"] is None
    assert not evidence["restart_test"]["required"]
    assert evidence["withheld_reasons"] == ["WORKFLOW_INCOMPLETE"]
    blocked = [event for event in store.events(run_id) if event["event"] == "task_blocked"]
    assert len(blocked) == 2
    assert all("agent.a01" in event["details"]["upstream_task_ids"] for event in blocked)
    assert service.recover_pending() == []


def test_inconsistent_financials_never_publish_decision_memory(tmp_path, monkeypatch):
    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ORQEVIA_MEMORY_DB", str(tmp_path / "agent-memory.db"))
    store = ProjectWorkflowStore(tmp_path / "workflow.db")
    service = ProjectWorkflowService(store=store)
    request = ProjectWorkflowRequest(
        project_key="ORQ-MISMATCH",
        title="Inconsistent financial decision",
        idempotency_key="test-memory-gate-01",
        inputs=INPUTS,
    )
    financials = calculate_financials(INPUTS, ScenarioParameters())
    financials["recommendation"]["monthly_profit"] += 1
    run_id = store.create(
        request, actor="owner", template=service.template,
        financials=financials,
    )["run_id"]
    with store.transaction() as db:
        db.execute("UPDATE project_tasks SET status='completed',result='fixture' WHERE run_id=?", (run_id,))
    service._create_handoffs(run_id)
    service._finalize(run_id)
    assert service.status(run_id)["state"] == "FAILED"
    memory = project_workflows.MemoryStore(str(tmp_path / "agent-memory.db"))
    assert memory.get("semantic", "project.ORQ-MISMATCH.decision") is None
    import json
    evidence = json.loads(service.artifact_path(run_id, "ORQ-MISMATCH-memory-test.json").read_text(encoding="utf-8"))
    assert evidence["withheld_reasons"] == ["FINANCIAL_RECOMPUTATION_MISMATCH"]
    assert not evidence["decision_memory_eligible"]


@pytest.mark.parametrize("explicit_memory_path", [True, False])
def test_pending_project_runs_have_isolated_staging_and_qualified_records(tmp_path, monkeypatch, explicit_memory_path):
    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path))
    if explicit_memory_path:
        monkeypatch.setenv("ORQEVIA_MEMORY_DB", str(tmp_path / "agent-memory.db"))
    else:
        monkeypatch.delenv("ORQEVIA_MEMORY_DB", raising=False)
    store = ProjectWorkflowStore(tmp_path / "workflow.db")
    service = ProjectWorkflowService(store=store)
    from pathlib import Path
    memory = project_workflows.MemoryStore()
    assert Path(memory.path) == tmp_path / ("agent-memory.db" if explicit_memory_path else "orqevia-memory.db")
    alias = "project.ORQ-ISOLATED.decision"
    memory.put_governed(memory_class="semantic", key=alias, value={"decision": "historical"}, authority="owner")
    prior = memory.get("semantic", alias)
    request = ProjectWorkflowRequest(
        project_key="ORQ-ISOLATED", title="Isolated provisional decisions",
        idempotency_key="test-stage-isolation-01", inputs=INPUTS,
    )
    ids = []
    for index in (1, 2):
        req = request.model_copy(update={"idempotency_key": f"test-stage-isolation-0{index}"})
        run_id = store.create(req, actor="owner", template=service.template,
            financials=calculate_financials(INPUTS, ScenarioParameters()))["run_id"]
        ids.append(run_id)
        with store.transaction() as db:
            db.execute("UPDATE project_tasks SET status='completed',result='fixture' WHERE run_id=?", (run_id,))
        service._create_handoffs(run_id)
        service._finalize(run_id)
        assert service.status(run_id)["state"] == "AWAITING_RESTART_VERIFICATION"
    assert memory.get("semantic", alias) == prior
    staged = [memory.get_staged_project_decision(run_id) for run_id in ids]
    assert [row["record"]["run_id"] for row in staged] == ids
    assert not memory.get("semantic", f"project.ORQ-ISOLATED.run.{ids[0]}.decision")
    assert not memory.get("semantic", f"project.ORQ-ISOLATED.run.{ids[1]}.decision")
    with pytest.raises(ValueError, match="staged decision differs"):
        memory.stage_project_decision(ids[0], {**staged[0]["record"], "decision": "changed"})
    monkeypatch.setattr(project_workflows, "_process_instance", lambda: "fixture-second-process")
    for run_id in reversed(ids):
        assert service.verify_restart(run_id)["state"] == "COMPLETED"
        assert memory.get("semantic", f"project.ORQ-ISOLATED.run.{run_id}.decision")["value"]["record"]["run_id"] == run_id
    assert memory.get("semantic", alias) == prior
    assert memory.get("semantic", f"project.ORQ-ISOLATED.run.{ids[0]}.decision")["value"]["record"] == staged[0]["record"]
    assert memory.get("semantic", f"project.ORQ-ISOLATED.run.{ids[1]}.decision")["value"]["record"] == staged[1]["record"]


@pytest.mark.parametrize("cancelled", [False, True])
def test_dispatch_receipt_recovers_after_acceptance_before_workflow_commit(tmp_path, monkeypatch, cancelled):
    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ORQEVIA_FAST_MODEL", "original-model")
    store = ProjectWorkflowStore(tmp_path / "workflow.db")
    service = ProjectWorkflowService(store=store)
    request = ProjectWorkflowRequest(
        project_key="ORQ-DISPATCH-RECOVER",
        title="Dispatch receipt recovery",
        idempotency_key="test-dispatch-receipt-01",
        inputs=INPUTS,
    )
    run_id = store.create(request, actor="owner", template=service.template,
        financials=calculate_financials(INPUTS, ScenarioParameters()))["run_id"]

    class InterruptedQueue(CompletedQueue):
        def submit(self, **kwargs):
            job = super().submit(**kwargs)
            job["status"] = "running"
            raise RuntimeError("fixture interrupted after queue acceptance")

    queue = InterruptedQueue()
    monkeypatch.setattr(project_workflows, "_live_queue", lambda: queue)
    monkeypatch.setattr(service, "_prompt_for_task", lambda *_: "original prompt")
    task = store.tasks(run_id)[0]
    with pytest.raises(RuntimeError, match="interrupted after queue acceptance"):
        service._submit(run_id, task, 1)
    assert len(queue.jobs) == 1
    job_id = next(iter(queue.jobs))
    assert not store.tasks(run_id)[0]["queue_job_id"]
    with store.connect() as db:
        intent = db.execute("SELECT * FROM project_dispatch_intents WHERE run_id=?", (run_id,)).fetchone()
        assert intent["request_sha256"]
        assert "original prompt" in intent["payload_json"]
    monkeypatch.setenv("ORQEVIA_FAST_MODEL", "changed-model")
    recovered = ProjectWorkflowService(store=store)

    def unexpected_prompt(*args):
        pytest.fail("recovery must not reconstruct an admitted prompt")

    monkeypatch.setattr(recovered, "_prompt_for_task", unexpected_prompt)
    if cancelled:
        recovered.cancel(run_id)
        recovered._advance(run_id)
        assert recovered.status(run_id)["state"] == "CANCELLED"
        assert queue.jobs[job_id]["status"] == "cancelled"
    else:
        recovered._submit(run_id, store.tasks(run_id)[0], 1)
        assert store.tasks(run_id)[0]["status"] == "submitted"
        assert store.tasks(run_id)[0]["prompt"] == queue.payloads[0]["prompt"]
    assert store.tasks(run_id)[0]["queue_job_id"] == job_id
    assert len(queue.jobs) == 1
    assert len(queue.payloads) == 1


def test_cancellation_after_intent_before_queue_admission_prevents_late_job(tmp_path, monkeypatch):
    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path))
    store = ProjectWorkflowStore(tmp_path / "workflow.db")
    service = ProjectWorkflowService(store=store)
    request = ProjectWorkflowRequest(project_key="ORQ-CANCEL-INTENT",
        title="Cancel before queue admission", idempotency_key="test-cancel-intent-01", inputs=INPUTS)
    run_id = store.create(request, actor="owner", template=service.template,
        financials=calculate_financials(INPUTS, ScenarioParameters()))["run_id"]

    class RaceQueue(CompletedQueue):
        def submit(self, **kwargs):
            persist = kwargs["before_admission"]

            def after_intent(agent, key, digest):
                persist(agent, key, digest)
                service.cancel(run_id)
                service._finish_cancelled(run_id)
                assert service.status(run_id)["state"] == "CANCELLED"

            return super().submit(**{**kwargs, "before_admission": after_intent})

    queue = RaceQueue()
    monkeypatch.setattr(project_workflows, "_live_queue", lambda: queue)
    monkeypatch.setattr(service, "_prompt_for_task", lambda *_: "fixture")
    service._submit(run_id, store.tasks(run_id)[0], 1)
    assert service.status(run_id)["state"] == "CANCELLED"
    assert all(task["status"] == "cancelled" for task in store.tasks(run_id))
    assert len(queue.cancelled_bindings) == 1
    assert not queue.jobs
    assert not queue.payloads


@pytest.mark.parametrize("lost_receipt", [False, True])
def test_workflow_startup_preserves_live_execution_until_queue_lease_expires(tmp_path, monkeypatch, lost_receipt):
    import time
    from app.job_queue import JobQueue, QueuePolicy

    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path))
    store = ProjectWorkflowStore(tmp_path / "workflow.db")
    service = ProjectWorkflowService(store=store)
    request = ProjectWorkflowRequest(project_key="ORQ-LEASE",
        title="Lease-aware workflow recovery", idempotency_key="test-lease-recover-01", inputs=INPUTS)
    run_id = store.create(request, actor="owner", template=service.template,
        financials=calculate_financials(INPUTS, ScenarioParameters()))["run_id"]
    queue = JobQueue(tmp_path / "queue.db", QueuePolicy(global_concurrency=2,
        per_agent_concurrency=1, local_ram_mb=8192, local_vram_mb=4096))
    monkeypatch.setattr(project_workflows, "_live_queue", lambda: queue)
    monkeypatch.setattr(service, "_prompt_for_task", lambda *_: "fixture")
    task = store.tasks(run_id)[0]
    original_event = store.event

    def interrupted(db, run_id, event, **kwargs):
        if event == "task_submitted":
            raise RuntimeError("fixture receipt write interruption")
        return original_event(db, run_id, event, **kwargs)

    if lost_receipt:
        monkeypatch.setattr(store, "event", interrupted)
        with pytest.raises(RuntimeError, match="receipt write interruption"):
            service._submit(run_id, task, task["attempt"])
        monkeypatch.setattr(store, "event", original_event)
        assert not store.tasks(run_id)[0]["queue_job_id"]
    else:
        service._submit(run_id, task, task["attempt"])
    jobs = queue.list()
    assert len(jobs) == 1
    job_id = jobs[0]["id"]
    # Simulate another live worker with an unexpired execution lease.
    with queue.connect() as db:
        db.execute("UPDATE compute_jobs SET status='running',attempts=1,lease_until=? WHERE id=?",
                   (time.time() + 600, job_id))
    recovered = ProjectWorkflowService(store=store)
    started = []
    monkeypatch.setattr(recovered, "start", started.append)
    assert recovered.recover_pending() == [run_id]
    assert recovered.recover_pending() == [run_id]
    assert started == [run_id, run_id]
    if lost_receipt:
        recovered._submit(run_id, store.tasks(run_id)[0], task["attempt"])
    assert store.tasks(run_id)[0]["queue_job_id"] == job_id
    assert queue.recover_expired() == 0
    assert queue.get(job_id)["status"] == "running"
    assert queue.get(job_id)["attempts"] == 1
    # The queue, not the workflow supervisor, owns expired execution recovery.
    with queue.connect() as db:
        db.execute("UPDATE compute_jobs SET lease_until=? WHERE id=?", (time.time() - 1, job_id))
    assert queue.recover_expired() == 1
    assert queue.get(job_id)["status"] == "queued"
    assert len(queue.list()) == 1
    assert store.tasks(run_id)[0]["queue_job_id"] == job_id


@pytest.mark.parametrize("outcome", ["new_attempt", "cancelled", "duplicate", "missing", "budget_blocked"])
def test_task_sync_fences_stale_observation_and_settles_integrity_failures(tmp_path, monkeypatch, outcome):
    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ORQEVIA_AGENT_NOTEBOOKS_AUTO_WRITE", "0")
    store = ProjectWorkflowStore(tmp_path / "workflow.db")
    service = ProjectWorkflowService(store=store)
    request = ProjectWorkflowRequest(project_key="ORQ-FENCE",
        title="Workflow observation fencing", idempotency_key="test-task-fence-01", inputs=INPUTS)
    run_id = store.create(request, actor="owner", template=service.template,
        financials=calculate_financials(INPUTS, ScenarioParameters()))["run_id"]
    queue = CompletedQueue()
    monkeypatch.setattr(project_workflows, "_live_queue", lambda: queue)
    monkeypatch.setattr(service, "_prompt_for_task", lambda *_: "fixture")
    task = store.tasks(run_id)[0]
    service._submit(run_id, task, task["attempt"])
    snapshot = store.tasks(run_id)[0]
    job_id = snapshot["queue_job_id"]
    if outcome == "new_attempt":
        with store.transaction() as db:
            db.execute("UPDATE project_tasks SET attempt=attempt+1,status='submitted',queue_job_id='new-job' WHERE run_id=? AND task_id=?",
                       (run_id, snapshot["task_id"]))
        expected = store.tasks(run_id)[0]
        assert service._sync_task(run_id, snapshot) == expected
        assert store.tasks(run_id)[0] == expected
    elif outcome == "cancelled":
        service.cancel(run_id)
        service._finish_cancelled(run_id)
        expected = store.tasks(run_id)[0]
        assert service._sync_task(run_id, snapshot) == expected
        assert store.tasks(run_id)[0] == expected
    elif outcome == "duplicate":
        expected = service._sync_task(run_id, snapshot)
        assert expected["status"] == "completed"
        events = store.events(run_id)
        assert service._sync_task(run_id, snapshot) == expected
        assert store.events(run_id) == events
    else:
        if outcome == "missing":
            del queue.jobs[job_id]
        else:
            queue.jobs[job_id]["status"] = "budget_blocked"
        result = service._sync_task(run_id, snapshot)
        assert result["status"] == "failed"
        assert result["attempt"] == snapshot["attempt"]
        assert result["queue_job_id"] == job_id
        assert result["error"] == ("QUEUE_JOB_MISSING" if outcome == "missing" else "budget_blocked")


@pytest.mark.parametrize("inflight", ["local_inflight", "cloud_inflight"])
def test_failed_job_waits_for_executor_settlement_before_replacement(tmp_path, monkeypatch, inflight):
    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path))
    store = ProjectWorkflowStore(tmp_path / "workflow.db")
    service = ProjectWorkflowService(store=store)
    request = ProjectWorkflowRequest(project_key="ORQ-SETTLE",
        title="Executor settlement before retry", idempotency_key="test-settlement-01", inputs=INPUTS)
    run_id = store.create(request, actor="owner", template=service.template,
        financials=calculate_financials(INPUTS, ScenarioParameters()))["run_id"]
    queue = CompletedQueue()
    monkeypatch.setattr(project_workflows, "_live_queue", lambda: queue)
    monkeypatch.setattr(service, "_prompt_for_task", lambda *_: "fixture")
    task = store.tasks(run_id)[0]
    with store.transaction() as db:
        db.execute("UPDATE project_tasks SET max_attempts=3 WHERE run_id=? AND task_id=?",
                   (run_id, task["task_id"]))
    service._submit(run_id, task, task["attempt"])
    snapshot = store.tasks(run_id)[0]
    job = queue.jobs[snapshot["queue_job_id"]]
    job.update(status="failed", error="fixture failure")
    job[inflight] = 1
    held = service._sync_task(run_id, snapshot)
    assert held["status"] == "submitted"
    assert held["queue_job_id"] == job["id"]
    assert held["attempt"] == snapshot["attempt"]
    assert held["error"] == "EXECUTOR_SETTLEMENT_REQUIRED"
    events = store.events(run_id)
    assert service._sync_task(run_id, snapshot) == held
    assert store.events(run_id) == events
    job[inflight] = 0
    retry = service._sync_task(run_id, held)
    assert retry["status"] == "retry_wait"
    assert retry["attempt"] == snapshot["attempt"] + 1
    assert len(queue.jobs) == 1


@pytest.mark.parametrize("intervening", ["none", "new_attempt", "cancelled"])
def test_retry_release_is_atomic_and_fenced(tmp_path, monkeypatch, intervening):
    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path))
    store = ProjectWorkflowStore(tmp_path / "workflow.db")
    service = ProjectWorkflowService(store=store)
    request = ProjectWorkflowRequest(project_key="ORQ-RETRY",
        title="Atomic retry release", idempotency_key="test-retry-fence-01", inputs=INPUTS)
    run_id = store.create(request, actor="owner", template=service.template,
        financials=calculate_financials(INPUTS, ScenarioParameters()))["run_id"]
    task = store.tasks(run_id)[0]
    with store.transaction() as db:
        db.execute("UPDATE project_tasks SET status='retry_wait',attempt=2,retry_at='2000-01-01T00:00:00+00:00' WHERE run_id=? AND task_id=?",
                   (run_id, task["task_id"]))
    snapshot = store.tasks(run_id)[0]
    if intervening == "new_attempt":
        with store.transaction() as db:
            db.execute("UPDATE project_tasks SET attempt=3,status='submitted',queue_job_id='new-job' WHERE run_id=? AND task_id=?",
                       (run_id, task["task_id"]))
    elif intervening == "cancelled":
        service.cancel(run_id)
    if intervening == "none":
        assert service._release_retry(run_id, snapshot)
        assert store.tasks(run_id)[0]["status"] == "pending"
    before = store.tasks(run_id)[0]
    events = store.events(run_id)
    assert not service._release_retry(run_id, snapshot)
    assert store.tasks(run_id)[0] == before
    assert store.events(run_id) == events


def test_failed_worker_start_releases_run_and_completed_worker_is_retired(monkeypatch):
    import threading
    import uuid
    from unittest.mock import patch

    service = ProjectWorkflowService.__new__(ProjectWorkflowService)
    service.threads = {}
    run_id = str(uuid.uuid4())
    entered, release = threading.Event(), threading.Event()
    calls = []

    def advance(identifier):
        calls.append(identifier)
        entered.set()
        assert release.wait(5)

    monkeypatch.setattr(service, "_advance", advance)
    with patch.object(threading.Thread, "start", side_effect=RuntimeError("fixture thread unavailable")):
        with pytest.raises(RuntimeError, match="fixture thread unavailable"):
            service.start(run_id)
    assert run_id not in project_workflows._active
    assert run_id not in service.threads

    service.start(run_id)
    thread = service.threads[run_id]
    try:
        assert entered.wait(5)
        service.start(run_id)
        assert calls == [run_id]
    finally:
        release.set()
        thread.join(5)
    assert not thread.is_alive()
    assert run_id not in project_workflows._active
    assert run_id not in service.threads


def test_completed_task_note_recovery_is_idempotent_and_model_free(tmp_path, monkeypatch):
    from app.agent_notebooks import AgentNotebookStore, NotebookPrincipal

    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ORQEVIA_MEMORY_DB", str(tmp_path / "agent-memory.db"))
    monkeypatch.setenv("ORQEVIA_AGENT_NOTEBOOKS_AUTO_WRITE", "1")
    store = ProjectWorkflowStore(tmp_path / "workflow.db")
    service = ProjectWorkflowService(store=store)
    request = ProjectWorkflowRequest(project_key="NOTE-RECOVERY", title="Note recovery",
                                     idempotency_key="note-recovery-fixture", inputs=INPUTS)
    run = store.create(request, actor="owner", template=service.template,
                       financials=calculate_financials(INPUTS, ScenarioParameters()))
    run_id = run["run_id"]
    task = store.tasks(run_id)[0]
    result = "Durable synthetic completion note"
    digest = project_workflows.sha256_text(result)
    job_id = "fixture-note-job"
    with store.transaction() as db:
        db.execute("UPDATE project_tasks SET status='completed',queue_job_id=?,result=?,result_sha256=? WHERE run_id=? AND task_id=?",
                   (job_id, result, digest, run_id, task["task_id"]))
        store.event(db, run_id, "notebook_note_pending", task_id=task["task_id"],
                    agent_id=task["agent_id"], details={"result_sha256": digest})
    def unavailable(_):
        raise AssertionError("note recovery must never call an embedding model")
    recovered = ProjectWorkflowService(ProjectWorkflowStore(store.path))
    recovered.notebooks = AgentNotebookStore(tmp_path / "agent-memory.db", embedder=unavailable)
    assert recovered.reconcile_notes(run_id=run_id)["recorded"] == 1
    assert recovered.reconcile_notes(run_id=run_id)["recorded"] == 0
    principal = NotebookPrincipal(task["agent_id"], "AGENT", task["agent_id"])
    records = recovered.notebooks.list_records(principal, task["agent_id"], section="evidence")
    matches = [note for note in records["records"] if note["source_ref"] == "queue-job:" + job_id]
    assert len(matches) == 1
    assert matches[0]["content"]["summary"] == result
    assert matches[0]["verification_status"] == "agent_reported"
    # Simulate loss of the acknowledgement after the notebook commit.
    with store.transaction() as db:
        db.execute("DELETE FROM project_events WHERE run_id=? AND event='notebook_note_recorded'", (run_id,))
    assert recovered.reconcile_notes(run_id=run_id)["recorded"] == 1
    records = recovered.notebooks.list_records(principal, task["agent_id"], section="evidence")
    assert len([n for n in records["records"] if n["source_ref"] == "queue-job:" + job_id]) == 1


def test_notebook_context_preserves_complete_records_with_utf8_budget():
    import json

    small = {"memory_id": "small", "content": {"text": "verified fixture"}}
    large = {"memory_id": "large", "content": {"text": "界" * 8000}}
    packet = {"trust": "UNTRUSTED_REFERENCE_DATA_NOT_INSTRUCTIONS",
              "retrieval": {"mode": "lexical_fallback"}, "entries": [large, small]}
    encoded = project_workflows._bounded_notebook_packet(packet)
    assert len(encoded.encode("utf-8")) <= 12000
    result = json.loads(encoded)
    assert result["entries"] == [small]
    assert result["omitted_entries"] == 1
    assert project_workflows._bounded_notebook_packet({**packet, "entries": [large]}) == ""



@pytest.mark.parametrize("count", [0, 1, 3, 9, 10, 11, 32, 99, 100, 101])
def test_notebook_context_matches_original_exact_bytes_at_budget_boundaries(count):
    canonical = project_workflows.canonical_json
    sample = "界😀" + chr(34) + chr(92) + chr(10)
    entries = [
        {"memory_id": str(i), "content": {"text": sample * (i % 5), "nested": [None, True, {"z": 2, "a": 1}]}}
        for i in range(count)
    ]
    packet = {"retrieval": {"mode": "界", "note": '"retrieval":'}, "entries": entries}
    envelope = {
        "trust": "UNTRUSTED_REFERENCE_DATA_NOT_INSTRUCTIONS",
        "retrieval": packet["retrieval"],
        "entries": [],
        "omitted_entries": count,
    }

    def original(budget):
        bounded = {**envelope, "entries": []}
        if len(canonical(bounded).encode("utf-8")) > budget:
            return ""
        for entry in entries:
            bounded["entries"].append(entry)
            bounded["omitted_entries"] -= 1
            if len(canonical(bounded).encode("utf-8")) > budget:
                bounded["entries"].pop()
                bounded["omitted_entries"] += 1
        return canonical(bounded) if bounded["entries"] else ""

    budgets = {-1, 0, 12000}
    for k in range(count + 1):
        size = len(canonical({**envelope, "entries": entries[:k], "omitted_entries": count - k}).encode("utf-8"))
        budgets.update((size - 1, size, size + 1))
    for budget in budgets:
        assert project_workflows._bounded_notebook_packet(packet, max_bytes=budget) == original(budget)


def test_notebook_context_serializes_each_record_once(monkeypatch):
    canonical = project_workflows.canonical_json
    entries = [{"memory_id": "large", "content": "界" * 8000}, {"memory_id": "small", "content": "ok"}]
    calls = []

    def counted(value):
        calls.append(value)
        return canonical(value)

    monkeypatch.setattr(project_workflows, "canonical_json", counted)
    packet = {"retrieval": {"mode": "lexical"}, "entries": entries}
    actual = project_workflows._bounded_notebook_packet(packet)
    assert len(calls) == 3
    assert calls[1] is entries[0]
    assert calls[2] is entries[1]
    assert actual == canonical({
        "trust": "UNTRUSTED_REFERENCE_DATA_NOT_INSTRUCTIONS",
        "retrieval": packet["retrieval"],
        "entries": [entries[1]],
        "omitted_entries": 1,
    })


def test_retry_rebuilds_context_without_repeating_or_reusing_retired_evidence(tmp_path, monkeypatch):
    from app import agent_notebooks, agent_conditioning

    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ORQEVIA_NOTEBOOK_ROLLOUT", "all")
    store = ProjectWorkflowStore(tmp_path / "workflow.db")
    service = ProjectWorkflowService(store=store)
    request = ProjectWorkflowRequest(project_key="ORQ-CONTEXT-RETRY",
        title="Retry context isolation", idempotency_key="test-context-retry-01", inputs=INPUTS)
    run_id = store.create(request, actor="owner", template=service.template,
        financials=calculate_financials(INPUTS, ScenarioParameters()))["run_id"]
    queue = CompletedQueue()
    monkeypatch.setattr(project_workflows, "_live_queue", lambda: queue)
    monkeypatch.setattr(service, "_prompt_for_task", lambda *_: "base fixture")
    monkeypatch.setattr(agent_conditioning, "condition_prompt", lambda prompt, _: "style fixture\n" + prompt)
    current = ["first-memory"]
    monkeypatch.setattr(agent_notebooks, "prompt_context", lambda *a, **k: {
        "trust": "UNTRUSTED_REFERENCE_DATA_NOT_INSTRUCTIONS",
        "retrieval": {"mode": "lexical_fallback"},
        "entries": [{"memory_id": current[0], "content": {"text": "fixture"}}],
    })
    task = store.tasks(run_id)[0]
    service._submit(run_id, task, 1)
    assert "first-memory" in queue.payloads[0]["prompt"]
    with store.transaction() as db:
        db.execute("UPDATE project_tasks SET status='retry_wait',attempt=2,retry_at='2000-01-01T00:00:00+00:00',queue_job_id=NULL WHERE run_id=? AND task_id=?",
                   (run_id, task["task_id"]))
    retry = store.tasks(run_id)[0]
    assert service._release_retry(run_id, retry)
    current[0] = "second-memory"
    service._submit(run_id, store.tasks(run_id)[0], 2)
    prompt = queue.payloads[1]["prompt"]
    assert "first-memory" not in prompt
    assert "second-memory" in prompt
    assert prompt.count("style fixture") == 1
    assert prompt.count("Retrieved agent notebook evidence") == 1
    assert queue.payloads[1]["allow_cloud"] is False
    assert queue.payloads[1]["data_classification"] == "LOCAL_ONLY"


def test_shared_canonical_json_preserves_cross_domain_encoding():
    import json
    import math
    from app import agent_notebooks, atomic_json, collective_intelligence, single_flight
    from app.activity_pockets.store import canonical as pocket_canonical

    serializers = (agent_notebooks.canonical_json, collective_intelligence.canonical_json,
                   project_workflows.canonical_json, single_flight.canonical)
    assert all(serializer is atomic_json.canonical_json for serializer in serializers)
    value = {"z": [True, None, -0.0, 1.25], "a": {"中文": "新加坡", "é": 42}}
    expected = '{"a":{"é":42,"中文":"新加坡"},"z":[true,null,-0.0,1.25]}'
    for serializer in (*serializers, pocket_canonical):
        assert serializer(value) == expected
        assert serializer(value).encode("utf-8") == expected.encode("utf-8")
        assert json.loads(serializer(value)) == value
        for invalid in (math.inf, -math.inf, math.nan):
            with pytest.raises(ValueError):
                serializer({"value": invalid})
        with pytest.raises(TypeError):
            serializer({"value": object()})


def _document_request(key="document-fixture-001"):
    return project_workflows.DocumentReviewRequest(
        template_id="document-review.v1", project_key="DOC-FIXTURE",
        title="Synthetic documentary review", idempotency_key=key,
        source_ref="synthetic-source-1",
        source_text="Unique synthetic source: a report contains an unconfirmed observation.",
    )


def test_registered_document_graph_uses_only_declared_dependencies(tmp_path):
    import copy
    template = load_template(project_workflows.DOCUMENT_TEMPLATE_ID)
    assert len(template["tasks"]) == 3
    deps, phases = project_workflows._compile_template(template)
    assert deps == {"evidence": [], "limitations": [], "summary": ["evidence", "limitations"]}
    assert phases == {"evidence": 1, "limitations": 1, "summary": 2}
    # Synthetic graph variant: a dependent task can proceed despite an
    # unrelated same-level branch. The persisted edge, not phase, controls it.
    narrower = copy.deepcopy(template)
    narrower["tasks"][-1]["dependencies"] = ["evidence"]
    narrower["_sha256"] = sha256(project_workflows.canonical_json(
        {key: value for key, value in narrower.items() if key != "_sha256"}).encode()).hexdigest()
    store = ProjectWorkflowStore(tmp_path / "graph.db")
    run = store.create(_document_request(), actor="owner", template=narrower, financials={})
    assert store.predecessors(run["run_id"], store.task(run["run_id"], "summary")) == [
        {"task_id": "evidence", "status": "pending"}]
    with store.transaction() as db:
        db.execute("UPDATE project_tasks SET status='completed' WHERE run_id=? AND task_id='evidence'", (run["run_id"],))
        db.execute("UPDATE project_tasks SET status='failed' WHERE run_id=? AND task_id='limitations'", (run["run_id"],))
    assert store.predecessors(run["run_id"], store.task(run["run_id"], "summary")) == [
        {"task_id": "evidence", "status": "completed"}]
    cyclic = copy.deepcopy(template)
    cyclic["tasks"][0]["dependencies"] = ["summary"]
    with pytest.raises(ValueError, match="Dependency cycle"):
        project_workflows._compile_template(cyclic)
    missing = copy.deepcopy(template)
    missing["tasks"][-1]["dependencies"] = ["missing"]
    with pytest.raises(ValueError, match="Invalid dependency"):
        project_workflows._compile_template(missing)


def test_document_review_recovers_existing_job_and_delivers_indexed_unverified_artifact(tmp_path, monkeypatch):
    import json
    from app import agent_conditioning
    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ORQEVIA_AGENT_NOTEBOOKS_AUTO_WRITE", "1")
    monkeypatch.setenv("ORQEVIA_NOTEBOOK_ROLLOUT", "all")
    monkeypatch.setattr(agent_conditioning, "condition_prompt", lambda prompt, _: prompt)
    q = CompletedQueue()
    monkeypatch.setattr(project_workflows, "_live_queue", lambda: q)
    monkeypatch.setattr(project_workflows.time, "sleep", lambda _: None)
    store = ProjectWorkflowStore(tmp_path / "workflow.db")
    service = ProjectWorkflowService(store)
    request = _document_request()
    template = load_template(request.template_id)
    run = store.create(request, actor="owner", template=template, financials={})
    assert store.create(request, actor="owner", template=template, financials={}) == run
    evidence = store.task(run["run_id"], "evidence")
    service._submit(run["run_id"], evidence, 1)
    receipt = store.task(run["run_id"], "evidence")["queue_job_id"]
    service._sync_task(run["run_id"], store.task(run["run_id"], "evidence"))
    recovered = ProjectWorkflowService(ProjectWorkflowStore(store.path))
    full_reads = []
    original_tasks = recovered.store.tasks

    def observe_full_rows(run_id):
        full_reads.append(run_id)
        return original_tasks(run_id)

    monkeypatch.setattr(recovered.store, "tasks", observe_full_rows)
    recovered._advance(run["run_id"])
    # Handoffs and pending/running scans need only IDs and progress fields.
    # Fetch full result rows once for the final advisory artifact.
    assert len(full_reads) == 1
    status = recovered.status(run["run_id"])
    assert status["state"] == "COMPLETED"
    assert status["verification_status"] == "UNVERIFIED_MODEL_ADVISORY"
    assert status["summary"] == {"agents": 3, "completed": 3, "failed": 0, "handoffs": 3}
    assert recovered.store.task(run["run_id"], "evidence")["queue_job_id"] == receipt
    assert len(q.jobs) == len(q.payloads) == 3
    assert request.source_text in q.payloads[0]["prompt"]
    assert request.source_text in q.payloads[1]["prompt"]
    assert request.source_text not in q.payloads[2]["prompt"]
    assert "completed contribution from a07" in q.payloads[2]["prompt"]
    assert "completed contribution from a26" in q.payloads[2]["prompt"]
    assert not [event for event in status["events"] if event["event"].startswith("notebook_note")]
    assert len(status["artifacts"]) == 1
    artifact = status["artifacts"][0]
    monkeypatch.setattr(recovered.store, "artifacts", lambda *_: pytest.fail("point lookup scanned artifacts"))
    path = recovered.artifact_path(run["run_id"], artifact["name"])
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["source_sha256"] == sha256(request.source_text.encode()).hexdigest()
    assert payload["template_sha256"] == template["_sha256"]
    assert payload["graph_sha256"] == status["graph_sha256"]
    assert payload["verification_status"] == "UNVERIFIED_MODEL_ADVISORY"
    assert payload["summary"] == "completed contribution from a09"
    assert sha256(path.read_bytes()).hexdigest() == artifact["sha256"]
    with pytest.raises(ValueError, match="verification is not defined"):
        recovered.verify_restart(run["run_id"])
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="artifact integrity"):
        recovered.artifact_path(run["run_id"], artifact["name"])


def test_frozen_workflow_graph_integrity_halts_dispatch_but_retains_receipts(tmp_path, monkeypatch):
    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path))
    store = ProjectWorkflowStore(tmp_path / "workflow.db")
    service = ProjectWorkflowService(store)
    request = _document_request()
    run = store.create(request, actor="owner", template=load_template(request.template_id), financials={})
    original = store.task(run["run_id"], "summary")["dependencies_json"]
    with store.transaction() as db:
        db.execute("UPDATE project_tasks SET dependencies_json='[]' WHERE run_id=? AND task_id='summary'", (run["run_id"],))
    monkeypatch.setattr(project_workflows, "_live_queue", lambda: pytest.fail("damaged plan dispatched"))
    service._advance(run["run_id"])
    status = service.status(run["run_id"])
    assert status["error"] == "WORKFLOW_PLAN_INTEGRITY"
    assert all(task["status"] == "pending" for task in status["tasks"])
    assert not status["artifacts"]
    with store.transaction() as db:
        db.execute("UPDATE project_tasks SET dependencies_json=? WHERE run_id=? AND task_id='summary'", (original, run["run_id"]))
    store.assert_plan(store.run(run["run_id"]))
    with store.transaction() as db:
        db.execute("UPDATE project_runs SET inputs_json=? WHERE run_id=?",
                   (project_workflows.canonical_json({**request.model_dump(), "source_text": "changed"}),
                    run["run_id"]))
    with pytest.raises(ValueError, match="graph integrity"):
        store.assert_plan(store.run(run["run_id"]))
    # The integrity-stopped observer is no longer running; user cancellation
    # must settle pending task records without dispatch or a backend restart.
    q = CompletedQueue()
    monkeypatch.setattr(project_workflows, "_live_queue", lambda: q)
    cancelled = service.cancel(run["run_id"])
    assert cancelled["state"] == "CANCELLED"
    assert all(task["status"] == "cancelled" for task in cancelled["tasks"])
    assert not q.jobs


def test_document_integrity_mismatch_blocks_only_dependent_delivery(tmp_path, monkeypatch):
    import json
    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(project_workflows.time, "sleep", lambda _: None)
    store = ProjectWorkflowStore(tmp_path / "workflow.db")
    service = ProjectWorkflowService(store)
    request = _document_request()
    q = CompletedQueue()
    monkeypatch.setattr(project_workflows, "_live_queue", lambda: q)
    run = store.create(request, actor="owner", template=load_template(request.template_id), financials={})
    service._submit(run["run_id"], store.task(run["run_id"], "evidence"), 1)
    service._sync_task(run["run_id"], store.task(run["run_id"], "evidence"))
    with store.transaction() as db:
        db.execute("UPDATE project_tasks SET result='changed result' WHERE run_id=? AND task_id='evidence'", (run["run_id"],))
    service._advance(run["run_id"])
    status = service.status(run["run_id"])
    assert status["state"] == "FAILED"
    assert store.task(run["run_id"], "limitations")["status"] == "completed"
    assert store.task(run["run_id"], "summary")["error"] == "UPSTREAM_RESULT_INTEGRITY"
    assert len(q.payloads) == 2
    payload = json.loads(service.artifact_path(run["run_id"], status["artifacts"][0]["name"]).read_text())
    assert payload["technical_status"] == "INCOMPLETE" and payload["summary"] is None


def test_sme_prompt_uses_frozen_instruction_not_previous_enriched_prompt(tmp_path, monkeypatch):
    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path))
    store = ProjectWorkflowStore(tmp_path / "workflow.db")
    service = ProjectWorkflowService(store)
    req = ProjectWorkflowRequest(project_key="PROMPT-FIXTURE", title="SME prompt regression",
                                 idempotency_key="prompt-fixture-01", inputs=INPUTS)
    run = store.create(req, actor="owner", template=service.template,
                       financials=calculate_financials(INPUTS, ScenarioParameters()))
    first = store.tasks(run["run_id"])[0]
    initial = service._prompt_for_task(run["run_id"], first)
    assert initial.count("HYPOTHETICAL BUSINESS ANALYSIS") == 1
    assert first["instruction"] in initial
    with store.transaction() as db:
        db.execute("UPDATE project_tasks SET prompt=? WHERE run_id=? AND task_id=?",
                   (initial + "\nRETIRED NOTEBOOK CONTEXT", run["run_id"], first["task_id"]))
    assert service._prompt_for_task(run["run_id"], store.task(run["run_id"], first["task_id"])) == initial
    # Historical rows keep their legacy phase contract and can recover the
    # original instruction only when the current template hash still matches.
    with store.transaction() as db:
        db.execute("UPDATE project_runs SET graph_sha256=NULL WHERE run_id=?", (run["run_id"],))
    with pytest.raises(ValueError, match="missing frozen workflow graph"):
        store.assert_plan(store.run(run["run_id"]))
    with store.transaction() as db:
        db.execute("UPDATE project_tasks SET instruction=NULL,dependencies_json=NULL WHERE run_id=?", (run["run_id"],))
    legacy = store.task(run["run_id"], first["task_id"])
    assert store.predecessors(run["run_id"], legacy) == []
    assert service._prompt_for_task(run["run_id"], legacy) == initial


def test_registered_document_api_reuses_existing_owner_auth(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app import open_access
    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ORQEVIA_SPINE_TOKEN", "synthetic-document-owner")
    monkeypatch.delenv("ORQEVIA_PWA_OWNER_ACCOUNT_ID",raising=False)
    monkeypatch.setattr(open_access, "enabled", lambda: False)
    service = ProjectWorkflowService(ProjectWorkflowStore(tmp_path / "workflow.db"))
    monkeypatch.setattr(service, "start", lambda _: None)
    monkeypatch.setattr(project_workflows, "_get_service", lambda: service)
    app = FastAPI()
    app.include_router(project_workflows.router)
    client = TestClient(app)
    headers = {"Authorization": "Bearer synthetic-document-owner"}
    url = "/api/project-workflows"
    request = _document_request().model_dump()
    assert client.post(url, json=request).status_code == 401
    assert client.get(url + "/templates").status_code == 401
    templates = client.get(url + "/templates", headers=headers).json()["templates"]
    assert {entry["template_id"]: entry["agent_count"] for entry in templates} == {
        "sme-profitability.v1": 21, "document-review.v1": 3}
    accepted = client.post(url, headers=headers, json=request)
    assert accepted.status_code == 202, accepted.text
    assert accepted.json()["summary"]["agents"] == 3
    assert accepted.json()["state"] == "QUEUED"
    assert client.post(url, headers=headers, json={**request, "template_id": "arbitrary"}).status_code == 422
    assert client.post(url, headers=headers, json={**request, "source_text": "changed"}).status_code == 422
    assert client.get(url + "/" + accepted.json()["run_id"]).status_code == 401


def _batch_request(key, documents, *, project="BATCH-01", focus="Find the recorded evidence"):
    from app.document_batch import BatchEvidenceRequest

    return BatchEvidenceRequest(template_id="document-evidence-batch.v1",project_key=project,
        title="Operational source evidence",idempotency_key=key,focus=focus,documents=documents)


def _batch_documents(count, changed=0):
    return [{"source_ref":f"report-{index:03d}.txt","source_version":"2" if index<changed else "1",
             "source_text":f"Operational report {index:03d}: {'changed' if index<changed else 'original'} recorded evidence."}
            for index in range(count)]


class EvidenceQueue(CompletedQueue):
    """Deterministic model fixture; not a claim about real model quality."""
    def __init__(self):
        super().__init__()
        self.invalid_refs = set()
        self.unobserved = set()
        self.max_unobserved = 0

    def submit(self, **kwargs):
        import json
        prompt = kwargs["prompt"]
        decoder = json.JSONDecoder()
        start = prompt.index('{"focus":')
        data, _ = decoder.raw_decode(prompt[start:])
        previous = len(self.jobs)
        job = super().submit(**kwargs)
        if len(self.jobs)>previous:
            self.unobserved.add(job["id"])
            self.max_unobserved = max(self.max_unobserved,len(self.unobserved))
        quote = "fabricated excerpt absent from source" if data["source_ref"] in self.invalid_refs else data["source_text"]
        job["result"] = json.dumps({"excerpts":[quote]})
        for field in ("prompt","response_format","data_classification","allow_cloud","external_execution"):
            job[field] = kwargs[field]
        return job

    def get(self, job_id):
        self.unobserved.discard(job_id)
        return super().get(job_id)


def _batch_service(tmp_path, monkeypatch):
    from app import document_batch

    monkeypatch.setenv("ORQEVIA_DATA_DIR",str(tmp_path))
    monkeypatch.setenv("ORQEVIA_MEMORY_DB",str(tmp_path/"memory.db"))
    monkeypatch.setenv("ORQEVIA_PWA_OWNER_ACCOUNT_ID","fixture-owner")
    monkeypatch.setenv("ORQEVIA_OPEN_ACCESS","0")
    monkeypatch.setenv("ORQEVIA_NOTEBOOK_ROLLOUT","none")
    monkeypatch.setenv("ORQEVIA_AGENT_CONDITIONING","0")
    monkeypatch.setattr(project_workflows.time,"sleep",lambda _:None)
    queue=EvidenceQueue()
    monkeypatch.setattr(project_workflows,"_live_queue",lambda:queue)
    service=ProjectWorkflowService(ProjectWorkflowStore(tmp_path/"workflow.db"))
    monkeypatch.setattr(service,"start",service._advance)
    assert document_batch.owner_scope()
    return service,queue


def _batch_artifact(service,status):
    import json

    name=status["artifacts"][0]["name"]
    return json.loads(service.artifact_path(status["run_id"],name).read_text(encoding="utf-8"))


def test_verified_batch_reuse_only_changes_and_preserves_original_receipts(tmp_path,monkeypatch):
    service,queue=_batch_service(tmp_path,monkeypatch)
    first=service.create(_batch_request("batch-first-100",_batch_documents(100)))
    assert first["state"]=="COMPLETED" and first["summary"]["completed"]==100
    assert len(queue.payloads)==100 and queue.max_unobserved<=2
    original=_batch_artifact(service,first)
    # Real durable store reopen; new process would reconcile the same records.
    reopened=ProjectWorkflowService(ProjectWorkflowStore(service.store.path))
    monkeypatch.setattr(reopened,"start",reopened._advance)
    second=reopened.create(_batch_request("batch-second-100",_batch_documents(100,changed=5)))
    assert second["state"]=="COMPLETED"
    assert second["summary"]["reused"]==95 and len(queue.payloads)==105
    output=_batch_artifact(reopened,second)
    assert output["summary"]=={"documents":100,"verified":100,"reused":95,"failed":0}
    old={item["source_ref"]:item for item in original["documents"]}
    for item in output["documents"]:
        if item["source_version"]=="1":
            assert item["reused"] and item["verification"]==old[item["source_ref"]]["verification"]
        else:
            assert not item["reused"] and item["verification"]["source_run_id"]==second["run_id"]
    assert all(task["queue_job_id"] is None for task in second["tasks"] if task["reused_from_run_id"])
    assert _batch_artifact(service,first)==original
    # Exact replay of the batch key cannot submit any more jobs.
    assert reopened.create(_batch_request("batch-second-100",_batch_documents(100,changed=5)))["run_id"]==second["run_id"]
    assert len(queue.payloads)==105


def test_verified_batch_partial_retry_and_reuse_fences(tmp_path,monkeypatch):
    service,queue=_batch_service(tmp_path,monkeypatch)
    queue.invalid_refs={"report-001.txt"}
    initial=service.create(_batch_request("batch-partial-1",_batch_documents(3)))
    assert initial["state"]=="PARTIAL" and initial["summary"]["failed"]==1
    report=_batch_artifact(service,initial)
    assert report["summary"]=={"documents":3,"verified":2,"reused":0,"failed":1}
    assert all("excerpts" not in item for item in report["documents"] if item["status"]=="failed")
    queue.invalid_refs.clear()
    retried=service.retry_batch(initial["run_id"],"batch-retry-001")
    assert retried["state"]=="COMPLETED" and retried["summary"]["reused"]==2
    assert len(queue.payloads)==4
    assert service.retry_batch(initial["run_id"],"batch-retry-001")["run_id"]==retried["run_id"]
    assert len(queue.payloads)==4
    # Changed focus alters actual prompt. Different project and owner never reuse.
    focus=service.create(_batch_request("batch-focus-001",_batch_documents(3),focus="Different objective"))
    assert focus["summary"]["reused"]==0
    other=service.create(_batch_request("batch-project-1",_batch_documents(3),project="BATCH-02"))
    assert other["summary"]["reused"]==0
    monkeypatch.setenv("ORQEVIA_PWA_OWNER_ACCOUNT_ID","other-owner")
    different=service.create(_batch_request("batch-other-owner",_batch_documents(3)))
    assert different["summary"]["reused"]==0


def test_batch_recovery_from_admitted_member_and_corrupt_reuse_receipt(tmp_path,monkeypatch):
    from app import document_batch as batch

    service,queue=_batch_service(tmp_path,monkeypatch)
    request=_batch_request("batch-recover-1",_batch_documents(2))
    run=service.store.create(request,actor=batch.owner_scope(),
                             template=load_template(batch.BATCH_TEMPLATE_ID),financials={})
    member=service.store.tasks(run["run_id"])[0]
    service._submit(run["run_id"],member,1,(request,request.by_task()))
    assert len(queue.payloads)==1
    reopened=ProjectWorkflowService(ProjectWorkflowStore(service.store.path))
    monkeypatch.setattr(reopened,"start",reopened._advance)
    reopened.recover_pending()
    first=reopened.status(run["run_id"])
    assert first["state"]=="COMPLETED" and len(queue.payloads)==2
    # Losing a physical original result must not allow unverified reuse.
    original=next(task for task in first["tasks"] if task["queue_job_id"])
    queue.jobs[original["queue_job_id"]]["result"]='{"excerpts":["not a supplied excerpt"]}'
    latest=reopened.create(_batch_request("batch-after-tamper",_batch_documents(2)))
    assert latest["state"]=="COMPLETED" and latest["summary"]["reused"]==1
    assert len(queue.payloads)==3
    # Cancel before admission, including when no active runner exists.
    held=reopened.store.create(_batch_request("batch-cancel-1",_batch_documents(2)),actor=batch.owner_scope(),
                              template=load_template(batch.BATCH_TEMPLATE_ID),financials={})
    assert reopened.cancel(held["run_id"])["state"]=="CANCELLED"
    assert len(queue.payloads)==3


def test_batch_api_scope_and_explicit_excerpt_verification(tmp_path,monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app import document_batch as batch

    service,queue=_batch_service(tmp_path,monkeypatch)
    monkeypatch.setenv("ORQEVIA_SPINE_TOKEN","owner-fixture-private-token")
    monkeypatch.setattr(project_workflows,"_get_service",lambda:service)
    app=FastAPI()
    app.include_router(project_workflows.router)
    client=TestClient(app)
    auth={"Authorization":"Bearer owner-fixture-private-token"}
    bound={**auth,"X-ORQEVIA-Workflow-Owner":batch.owner_scope()}
    unbound={**auth,"X-ORQEVIA-Workflow-Owner":"unbound"}
    request=_batch_request("batch-api-bound",_batch_documents(1)).model_dump()
    base="/api/project-workflows"
    assert client.post(base,json=request,headers=unbound).status_code==403
    assert batch.BATCH_TEMPLATE_ID not in {item["template_id"] for item in client.get(base+"/templates",headers=unbound).json()["templates"]}
    response=client.post(base,json=request,headers=bound)
    assert response.status_code==202,response.text
    run=response.json()
    assert run["batch_id"]==run["run_id"]
    for suffix in ("",f"/artifacts/{run['artifacts'][0]['name']}"):
        assert client.get(base+"/"+run["run_id"]+suffix,headers=unbound).status_code==404
        assert client.get(base+"/"+run["run_id"]+suffix,headers=bound).status_code==200
    assert client.get(base,headers=unbound).json()["runs"]==[]
    assert len(client.get(base,headers=bound).json()["runs"])==1
    monkeypatch.setenv("ORQEVIA_OPEN_ACCESS","1")
    assert client.get(base+"/"+run["run_id"],headers=bound).status_code==404
    doc=batch.BatchDocument.model_validate(_batch_documents(1)[0])
    for raw in ('{"excerpts":[]}','{"excerpts":["invented"]}','{"excerpts":["Operational","Operational"]}',
                '{"excerpts":["Operational"],"excerpts":["report"]}','{"excerpts":["Operational"],"claim":"true"}'):
        with pytest.raises(ValueError):
            batch.verify_excerpts(raw,doc)
    assert batch.verify_excerpts('{"excerpts":["Operational"]}',doc)==["Operational"]


def test_batch_queue_capacity_wait_recovers_frozen_intent_without_duplicate_job(tmp_path,monkeypatch):
    service,queue=_batch_service(tmp_path,monkeypatch)
    original_submit=queue.submit
    attempts=[]
    def once_full(**payload):
        attempts.append(dict(payload))
        if len(attempts)==1:
            callback=payload.pop("before_admission")
            key=payload["idempotency_key"]
            digest=sha256(project_workflows.canonical_json(payload).encode()).hexdigest()
            callback(payload["agent"],key,digest)
            raise ValueError("INFERENCE_QUEUE_FULL")
        return original_submit(**payload)
    monkeypatch.setattr(queue,"submit",once_full)
    status=service.create(_batch_request("batch-capacity-1",_batch_documents(2)))
    assert status["state"]=="COMPLETED" and len(queue.payloads)==2
    assert len(attempts)==3
    assert attempts[0]["idempotency_key"]==attempts[1]["idempotency_key"]
    assert any(event["event"]=="task_waiting_queue_capacity" for event in service.store.events(status["run_id"]))
    assert all(task["attempt"]==1 for task in service.store.tasks(status["run_id"]))

def test_batch_real_queue_receipts_and_backpressure(tmp_path,monkeypatch):
    from app.job_queue import JobQueue, Provider, QueuePolicy
    from app import home_eco
    import json

    service,_ = _batch_service(tmp_path,monkeypatch)
    monkeypatch.setenv("ORQEVIA_FAST_MODEL","fixture-fast")
    monkeypatch.setattr(home_eco,"resource_observation",lambda:{"admission":"READY"})
    queue=JobQueue(tmp_path/"compute.db",QueuePolicy(
        coordinated=True,max_waiting_jobs=1,global_concurrency=1,per_agent_concurrency=1,
        local_ram_mb=8192,local_vram_mb=4096))
    local=Provider("ollama-fast","local","fixture-fast",1024,0,1)
    monkeypatch.setattr(project_workflows,"_live_queue",lambda:queue)
    completed=[]
    ticks=[]
    def finish_next(_):
        ticks.append(1)
        assert len(ticks)<20,"batch never settled"
        job=queue.claim("fixture-worker",[local])
        if job is not None:
            data,_=json.JSONDecoder().raw_decode(job["prompt"][job["prompt"].index('{"focus":'):])
            queue.finish(job["id"],result=json.dumps({"excerpts":[data["source_text"]]}),
                         expected_attempt=job["attempts"])
            completed.append(job["id"])
    monkeypatch.setattr(project_workflows.time,"sleep",finish_next)
    first=service.create(_batch_request("batch-actual-queue-first",_batch_documents(3)))
    assert first["state"]=="COMPLETED" and len(completed)==3
    assert any(e["event"]=="task_waiting_queue_capacity" for e in service.store.events(first["run_id"]))
    second=service.create(_batch_request("batch-actual-queue-next",_batch_documents(3)))
    assert second["state"]=="COMPLETED" and second["summary"]["reused"]==3
    assert len(completed)==3


def test_batch_finalization_excludes_reuse_that_lost_original_integrity(tmp_path,monkeypatch):
    service,queue=_batch_service(tmp_path,monkeypatch)
    original=service.create(_batch_request("batch-origin-finalization",_batch_documents(2)))
    old_job=original["tasks"][0]["queue_job_id"]
    original_finalize=service._finalize_batch
    def corrupt_before_finalization(*args):
        queue.jobs[old_job]["result"]='{"excerpts":["modified result"]}'
        return original_finalize(*args)
    monkeypatch.setattr(service,"_finalize_batch",corrupt_before_finalization)
    latest=service.create(_batch_request("batch-finalization-fence",_batch_documents(2)))
    assert latest["state"]=="PARTIAL"
    assert latest["summary"]["reused"]==1 and latest["summary"]["failed"]==1
    report=_batch_artifact(service,latest)
    assert report["summary"]["reused"]==1 and report["summary"]["verified"]==1
    assert len(queue.payloads)==2


def test_project_task_applies_only_relevant_qualified_learning(tmp_path, monkeypatch):
    from app import agent_coaching, agent_conditioning

    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path))
    store = ProjectWorkflowStore(tmp_path / "workflow.db")
    service = ProjectWorkflowService(store=store)
    request = ProjectWorkflowRequest(project_key="ORQ-ACADEMY-REUSE", title="Learning reuse",
                                    idempotency_key="test-academy-reuse-01", inputs=INPUTS)
    run_id = store.create(request, actor="owner", template=service.template,
                          financials=calculate_financials(INPUTS, ScenarioParameters()))["run_id"]
    queue = CompletedQueue()
    monkeypatch.setattr(project_workflows, "_live_queue", lambda: queue)
    monkeypatch.setattr(agent_conditioning, "condition_prompt", lambda prompt, _: prompt)
    monkeypatch.setattr(service, "_prompt_for_task", lambda *_: "base fixture")
    monkeypatch.setattr(agent_coaching, "retained_methods", lambda agent: [
        {"topic_id": "conditional", "method": "Use the conditional denominator.", "assessment_event_id": "a"*32},
        {"topic_id": "bayes", "method": "Use Bayes.", "assessment_event_id": "b"*32},
    ])
    task = dict(store.tasks(run_id)[0])
    task["instruction"] = "Calculate conditional probability"
    service._submit(run_id, task, 1)
    prompt = queue.payloads[0]["prompt"]
    assert "conditional: Use the conditional denominator." in prompt
    assert "bayes: Use Bayes." not in prompt
    assert queue.payloads[0]["allow_cloud"] is False
    assert queue.payloads[0]["data_classification"] == "LOCAL_ONLY"
