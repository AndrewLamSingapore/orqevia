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


def test_all_registered_agents_receive_only_declared_atomic_inputs():
    from app.agent_registry import registered_agent_ids

    actors = sorted(registered_agent_ids(include_orchestrator=False))
    assert len(actors) == 21
    inputs = {actor: {"value": index} for index, actor in enumerate(actors)}
    inputs["unrelated"] = {"value": "not part of any task"}
    tasks = tuple(Task(actor, (), actor, "read", input_keys=(actor,)) for actor in actors)

    def read(task, values, dependencies):
        assert set(values) == {task.agent}
        assert dependencies == {}
        value = values[task.agent]["value"]
        values[task.agent]["value"] = -1
        return value

    result = execute(tasks, {"read": read}, inputs, workers=3)
    assert result["status"] == "COMPLETED"
    assert {actor: row["result"] for actor, row in result["tasks"].items()} == {
        actor: index for index, actor in enumerate(actors)}
    assert all(inputs[actor]["value"] == index for index, actor in enumerate(actors))


def test_atomic_input_projection_preserves_dependency_and_mutation_isolation(tmp_path):
    tasks = (Task("first", (), "a17", "produce", input_keys=("fact",)),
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
