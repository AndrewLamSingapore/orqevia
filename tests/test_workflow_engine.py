import threading
import pytest
from app.workflow_engine import Task,execute,save_template,load_template,validate


def test_real_dependencies_and_independent_parallel_progress(tmp_path):
    barrier=threading.Barrier(2,timeout=2)
    def independent(task,inputs,dependencies):
        barrier.wait()
        return inputs['value']*2
    def aggregate(task,inputs,dependencies):
        assert set(dependencies)=={'build','test'}
        return sum(row['result'] for row in dependencies.values())
    tasks=(Task('build',(),'a17','prepare'),Task('test',(),'a18','prepare'),
           Task('artifact',('build','test'),'a09','aggregate'))
    result=execute(tasks,{'prepare':independent,'aggregate':aggregate},{'value':3},workers=2)
    assert result['tasks']['artifact']['result']==12
    path=tmp_path/'workflow.json'
    digest=save_template(path,name='verified preparation',version='1',tasks=tasks,input_names=['value'])
    repeat=execute(load_template(path,digest),{'prepare':independent,'aggregate':aggregate},{'value':7},workers=2)
    assert repeat['tasks']['artifact']['result']==28


def test_failure_isolation_unknown_operation_and_cycle():
    tasks=(Task('bad',(),'a17','unknown'),Task('dependent',('bad',),'a18','good'),Task('independent',(),'a09','good'))
    result=execute(tasks,{'good':lambda *args:'ok'},{})
    assert result['tasks']['bad']['status']=='FAILED'
    assert result['tasks']['dependent']['status']=='BLOCKED'
    assert result['tasks']['independent']['status']=='COMPLETED'
    with pytest.raises(ValueError,match='cycle'):
        validate((Task('a',('b',),'a17','x'),Task('b',('a',),'a18','x')))


@pytest.mark.parametrize("mode", ["valid", "input_overflow", "output_overflow"])
def test_all_registered_responsibilities_obey_atomic_contracts(mode, monkeypatch):
    from app import compute_profile
    from app.agent_registry import load_agent_registry, registered_agent_ids, responsibility_owner

    # Synthetic direct handlers, not model or live agent certification.
    monkeypatch.setattr(compute_profile, "runtime_compute_profile", lambda: None)
    actors = registered_agent_ids(include_orchestrator=False)
    owners = {capability: agent["id"]
              for agent in load_agent_registry()["agents"]
              for capability in agent["capability_requirements"]}
    assert len(actors) == 21
    assert set(owners) == {f"responsibility.a{index:02d}" for index in range(1, 30)}
    assert set(owners.values()) == actors
    assert all(responsibility_owner(capability) == actor for capability, actor in owners.items())

    inputs = {capability: {"value": index}
              for index, capability in enumerate(sorted(owners))}
    inputs["unrelated"] = {"value": "not part of any task"}
    tasks = tuple(
        Task(capability, (), actor, "read", input_keys=(capability,), output_keys=("value",),
             max_input_bytes=1 if mode == "input_overflow" else 256,
             max_output_bytes=1 if mode == "output_overflow" else 64)
        for capability, actor in owners.items()
    )
    dependents = tuple(
        Task("verify:" + capability, (capability,), actor, "verify", input_keys=(),
             output_keys=("value",), max_input_bytes=512, max_output_bytes=64)
        for capability, actor in owners.items()
    )
    independent = Task("independent", (), "a26", "safe", input_keys=(), output_keys=(),
                       max_input_bytes=64, max_output_bytes=2)
    observed = set()
    lock = threading.Lock()

    def read(task, values, dependencies):
        assert owners[task.id] == task.agent
        assert set(values) == {task.id}
        assert dependencies == {}
        value = values[task.id]["value"]
        values[task.id]["value"] = -1
        with lock:
            observed.add(task.id)
        return {"value": value}

    def verify(task, values, dependencies):
        capability = task.dependencies[0]
        assert values == {}
        assert set(dependencies) == {capability}
        assert dependencies[capability]["status"] == "COMPLETED"
        return dependencies[capability]["result"]

    result = execute(tasks + dependents + (independent,),
                     {"read": read, "verify": verify, "safe": lambda *args: {}},
                     inputs, workers=3)
    rows = result["tasks"]
    assert rows["independent"]["status"] == "COMPLETED"
    assert observed == (set() if mode == "input_overflow" else set(owners))
    if mode == "valid":
        assert result["status"] == "COMPLETED"
        for capability in owners:
            assert rows[capability]["result"] == inputs[capability]
            assert rows["verify:" + capability]["result"] == inputs[capability]
    else:
        assert result["status"] == "COMPLETED_WITH_FAILURES"
        for capability in owners:
            assert rows[capability]["status"] == "FAILED"
            assert "result" not in rows[capability]
            assert rows["verify:" + capability]["status"] == "BLOCKED"
    assert all(inputs[capability]["value"] == index
               for index, capability in enumerate(sorted(owners)))


def test_atomic_input_projection_preserves_dependency_and_mutation_isolation(tmp_path):
    tasks = (Task("first", (), "a17", "produce", input_keys=("fact",), output_keys=("value",)),
             Task("next", ("first",), "a18", "verify", input_keys=()),
             Task("legacy", (), "a09", "legacy"))
    inputs = {"fact": {"value": 7}, "other": "unrelated"}

    def produce(task, values, deps):
        assert set(values) == {"fact"}
        values["fact"]["value"] += 1
        return values["fact"]

    def verify(task, values, deps):
        assert values == {}
        assert set(deps) == {"first"}
        assert deps["first"]["result"] == {"value": 8}
        deps["first"]["result"]["value"] = 99
        return True

    handlers = {"produce": produce, "verify": verify,
                "legacy": lambda task, values, deps: values}
    path = tmp_path / "atomic.json"
    digest = save_template(path, name="atomic", version="1", tasks=tasks, input_names=list(inputs))
    assert load_template(path, digest) == tasks
    result = execute(load_template(path, digest), handlers, inputs)
    assert result["status"] == "COMPLETED"
    assert result["tasks"]["first"]["result"] == {"value": 8}
    assert result["tasks"]["legacy"]["result"] == inputs
    assert inputs["fact"]["value"] == 7


@pytest.mark.parametrize("keys", [("missing",), ("present", "present"), ("",), ["present"], ("present", 1)])
def test_invalid_atomic_input_declarations_rejected_before_dispatch(keys):
    calls = []
    tasks = (Task("valid", (), "a17", "run"),
             Task("invalid", (), "a18", "run", input_keys=keys))
    with pytest.raises(ValueError, match="atomic task input"):
        execute(tasks, {"run": lambda *args: calls.append(args)}, {"present": 1})
    assert calls == []


@pytest.mark.parametrize("bad_result", [{"extra": 1, "value": 2}, {}, "wrong type"])
def test_atomic_output_mismatch_fails_and_blocks_dependents(bad_result):
    calls = []
    tasks = (Task("producer", (), "a17", "produce", output_keys=("value",)),
             Task("dependent", ("producer",), "a18", "consume"),
             Task("independent", (), "a09", "safe", output_keys=()))
    result = execute(tasks, {"produce": lambda *args: bad_result,
                            "consume": lambda *args: calls.append(args),
                            "safe": lambda *args: {}}, {})
    assert result["tasks"]["producer"]["status"] == "FAILED"
    assert result["tasks"]["dependent"]["status"] == "BLOCKED"
    assert result["tasks"]["independent"]["status"] == "COMPLETED"
    assert calls == []


@pytest.mark.parametrize("keys", [("value", "value"), ("",), ["value"], ("value", 1)])
def test_invalid_atomic_output_declaration_rejected_before_dispatch(keys):
    calls = []
    with pytest.raises(ValueError, match="atomic task output"):
        execute((Task("bad", (), "a17", "run", output_keys=keys),),
                {"run": lambda *args: calls.append(args)}, {})
    assert calls == []


@pytest.mark.parametrize("field", ["max_input_bytes", "max_output_bytes"])
@pytest.mark.parametrize("value", [True, 0, -1, 2_000_001, 1.5, "100"])
def test_invalid_payload_budget_is_rejected_before_dispatch(field, value):
    calls = []
    task = Task("bad", (), "a17", "run", **{field: value})
    with pytest.raises(ValueError, match="byte budget"):
        execute((task,), {"run": lambda *args: calls.append(args)}, {})
    assert calls == []


def test_atomic_payload_budget_exact_boundary_and_template(tmp_path):
    import json

    inputs = {"text": "中文🙂"}
    output = {"value": inputs["text"]}
    size = lambda value: len(json.dumps(value, ensure_ascii=True, separators=(",", ":"),
                                       allow_nan=False).encode("ascii"))
    input_bytes = size({"inputs": inputs, "dependencies": {}})
    output_bytes = size(output)
    tasks = (Task("read", (), "a17", "run", input_keys=("text",), output_keys=("value",),
                  max_input_bytes=input_bytes, max_output_bytes=output_bytes),)
    path = tmp_path / "budgeted.json"
    digest = save_template(path, name="budgeted", version="1", tasks=tasks, input_names=["text"])
    assert load_template(path, digest) == tasks
    handlers = {"run": lambda task, values, deps: {"value": values["text"]}}
    result = execute(tasks, handlers, {**inputs, "unrelated": "x" * 10000})
    assert result["tasks"]["read"]["result"] == output

    from dataclasses import replace
    calls = []
    smaller = (replace(tasks[0], max_input_bytes=input_bytes - 1),)
    result = execute(smaller, {"run": lambda *args: calls.append(args)}, inputs)
    assert result["tasks"]["read"]["status"] == "FAILED"
    assert calls == []
    smaller = (replace(tasks[0], max_output_bytes=output_bytes - 1),)
    result = execute(smaller, handlers, inputs)
    assert result["tasks"]["read"]["status"] == "FAILED"


def test_dependency_payload_budget_blocks_before_consumer_runs():
    calls = []
    tasks = (Task("produce", (), "a17", "produce"),
             Task("consume", ("produce",), "a18", "consume", input_keys=(), max_input_bytes=128),
             Task("next", ("consume",), "a09", "consume"))
    result = execute(tasks, {"produce": lambda *args: {"value": "x" * 1000},
                             "consume": lambda *args: calls.append(args)}, {})
    assert result["tasks"]["produce"]["status"] == "COMPLETED"
    assert result["tasks"]["consume"]["status"] == "FAILED"
    assert result["tasks"]["next"]["status"] == "BLOCKED"
    assert calls == []


@pytest.mark.parametrize("output", [float("nan"), object(), {"value": "x" * 1000}])
def test_invalid_or_oversized_output_never_reaches_dependents(output):
    calls = []
    tasks = (Task("produce", (), "a17", "produce", max_output_bytes=128),
             Task("consume", ("produce",), "a18", "consume"))
    result = execute(tasks, {"produce": lambda *args: output,
                             "consume": lambda *args: calls.append(args)}, {})
    assert result["tasks"]["produce"]["status"] == "FAILED"
    assert result["tasks"]["consume"]["status"] == "BLOCKED"
    assert calls == []


@pytest.mark.parametrize("available,expected", [(1048575, "FAILED"), (1048576, "COMPLETED")])
def test_budgeted_atomic_work_respects_existing_measured_memory_reserve(monkeypatch, available, expected):
    from types import SimpleNamespace
    import psutil
    from app import compute_profile

    monkeypatch.setattr(compute_profile, "runtime_compute_profile", lambda: {"minimum_available_mib": 1})
    monkeypatch.setattr(psutil, "virtual_memory", lambda: SimpleNamespace(available=available))
    calls = []
    tasks = (Task("budgeted", (), "a17", "run", max_input_bytes=1024, max_output_bytes=1024),
             Task("dependent", ("budgeted",), "a18", "run"),
             Task("legacy", (), "a09", "run"))

    def run(task, inputs, deps):
        calls.append(task.id)
        return {"value": 1}

    result = execute(tasks, {"run": run}, {}, workers=1)["tasks"]
    assert result["budgeted"]["status"] == expected
    assert result["legacy"]["status"] == "COMPLETED"
    if expected == "FAILED":
        assert result["budgeted"]["error"] == "PermissionError"
        assert result["dependent"]["status"] == "BLOCKED"
        assert calls == ["legacy"]
    else:
        assert result["dependent"]["status"] == "COMPLETED"
        assert set(calls) == {"budgeted", "dependent", "legacy"}


def test_budgeted_work_retains_optional_profile_fallback(monkeypatch):
    from app import compute_profile
    monkeypatch.setattr(compute_profile, "runtime_compute_profile", lambda: None)
    result = execute((Task("bounded", (), "a17", "run", max_output_bytes=16),),
                     {"run": lambda *args: {"ok": True}}, {})
    assert result["tasks"]["bounded"]["status"] == "COMPLETED"


@pytest.mark.parametrize("value", [True, 0, -1, 3_600_001, 1.5, "100"])
def test_invalid_result_elapsed_budget_rejected_before_dispatch(value):
    calls = []
    task = Task("bad", (), "a17", "run", max_result_elapsed_ms=value)
    with pytest.raises(ValueError, match="result elapsed budget"):
        execute((task,), {"run": lambda *args: calls.append(args)}, {})
    assert calls == []


@pytest.mark.parametrize("elapsed_ns,expected", [(10_000_000, "COMPLETED"), (10_000_001, "FAILED")])
def test_atomic_result_deadline_boundary_and_failure_isolation(monkeypatch, tmp_path, elapsed_ns, expected):
    from app import workflow_engine

    clock = [100_000_000]
    monkeypatch.setattr(workflow_engine, "monotonic_ns", lambda: clock[0])
    calls = []
    tasks = (Task("produce", (), "a17", "produce", max_result_elapsed_ms=10),
             Task("dependent", ("produce",), "a18", "consume"),
             Task("independent", (), "a09", "independent"))
    path = tmp_path / "deadline.json"
    digest = save_template(path, name="deadline", version="1", tasks=tasks, input_names=[])
    assert load_template(path, digest) == tasks

    def produce(*args):
        clock[0] += elapsed_ns
        return {"value": 1}

    result = execute(tasks, {"produce": produce,
                             "consume": lambda *args: calls.append("consume"),
                             "independent": lambda *args: "ok"}, {}, workers=1)["tasks"]
    assert result["produce"]["status"] == expected
    assert result["independent"]["status"] == "COMPLETED"
    if expected == "FAILED":
        assert result["produce"]["error"] == "TimeoutError"
        assert "result" not in result["produce"]
        assert result["dependent"]["status"] == "BLOCKED"
        assert calls == []
    else:
        assert result["dependent"]["status"] == "COMPLETED"
        assert calls == ["consume"]


def test_expired_preparation_never_invokes_handler(monkeypatch):
    from app import workflow_engine

    clock = iter([0, 1_000_001])
    monkeypatch.setattr(workflow_engine, "monotonic_ns", lambda: next(clock))
    calls = []
    result = execute((Task("expired", (), "a17", "run", max_result_elapsed_ms=1),),
                     {"run": lambda *args: calls.append(args)}, {})
    assert result["tasks"]["expired"]["error"] == "TimeoutError"
    assert calls == []


def test_legacy_tasks_do_not_sample_result_deadline_clock(monkeypatch):
    from app import workflow_engine

    monkeypatch.setattr(workflow_engine, "monotonic_ns", lambda: pytest.fail("Unexpected deadline clock"))
    result = execute((Task("legacy", (), "a17", "run"),), {"run": lambda *args: "ok"}, {})
    assert result["tasks"]["legacy"]["result"] == "ok"


def test_atomic_workflow_does_not_copy_unreferenced_inputs():
    class Unused:
        def __deepcopy__(self, memo):
            pytest.fail("Unreferenced input must not be copied")

    tasks = (Task("first", (), "a17", "read", input_keys=("left",)),
             Task("second", (), "a18", "read", input_keys=("right",)),
             Task("join", ("first", "second"), "a09", "join", input_keys=()))
    original = {"left": {"value": 3}, "right": {"value": 7}, "unrelated": Unused()}

    def read(task, values, deps):
        assert set(values) == set(task.input_keys)
        value = values[task.input_keys[0]]
        value["value"] += 1
        return value

    def join(task, values, deps):
        assert values == {}
        return sum(row["result"]["value"] for row in deps.values())

    result = execute(tasks, {"read": read, "join": join}, original)
    assert result["tasks"]["join"]["result"] == 12
    assert original["left"] == {"value": 3}
    assert original["right"] == {"value": 7}


def test_mixed_legacy_and_projected_workflow_retains_full_snapshot():
    tasks = (Task("projected", (), "a17", "read", input_keys=("left",)),
             Task("legacy", ("projected",), "a18", "read"))
    original = {"left": {"value": 3}, "right": {"value": 7}}
    result = execute(tasks, {"read": lambda task, values, deps: values}, original)
    assert result["tasks"]["projected"]["result"] == {"left": {"value": 3}}
    assert result["tasks"]["legacy"]["result"] == original


def test_unconsumed_handoff_is_still_validated_before_dispatch(monkeypatch):
    from app import handoff

    def invalid(_):
        raise ValueError("invalid fixture handoff")

    monkeypatch.setattr(handoff, "validate_handoff", invalid)
    calls = []
    with pytest.raises(ValueError, match="invalid fixture handoff"):
        execute((Task("first", (), "a17", "read", input_keys=()),),
                {"read": lambda *args: calls.append(args)}, {"handoff": {}})
    assert calls == []


def test_static_priority_order_preserves_dependencies_and_id_ties():
    calls = []
    tasks = (
        Task("child", ("parent",), "a17", "run", priority=100),
        Task("zeta", (), "a18", "run", priority=80),
        Task("parent", (), "a09", "run", priority=10),
        Task("alpha", (), "a18", "run", priority=80),
    )
    def run(task, values, deps):
        calls.append(task.id)
        return task.id

    result = execute(tasks, {"run": run}, {}, workers=1)
    assert result["status"] == "COMPLETED"
    assert calls == ["alpha", "zeta", "parent", "child"]


@pytest.mark.parametrize("copied", [{}, {"value": "x" * 128}, {"value": float("nan")}])
def test_atomic_output_contract_applies_to_the_actual_released_snapshot(monkeypatch, copied):
    from app import compute_profile

    monkeypatch.setattr(compute_profile, "runtime_compute_profile", lambda: None)

    class ChangedSnapshot(dict):
        def __deepcopy__(self, memo):
            return copied

    calls = []
    tasks = (
        Task("producer", (), "a17", "produce", input_keys=(), output_keys=("value",),
             max_output_bytes=64),
        Task("dependent", ("producer",), "a18", "consume", input_keys=()),
        Task("independent", (), "a26", "safe", input_keys=()),
    )
    result = execute(tasks, {
        "produce": lambda *args: ChangedSnapshot(value=1),
        "consume": lambda *args: calls.append("dependent"),
        "safe": lambda *args: "ok",
    }, {})
    assert result["status"] == "COMPLETED_WITH_FAILURES"
    assert result["tasks"]["producer"]["status"] == "FAILED"
    assert "result" not in result["tasks"]["producer"]
    assert result["tasks"]["dependent"]["status"] == "BLOCKED"
    assert result["tasks"]["independent"]["result"] == "ok"
    assert calls == []
