"""Dependency-aware direct scheduling within bounded worker capacity."""
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from copy import deepcopy
from dataclasses import dataclass, asdict
import hashlib
import json
from pathlib import Path
import time
from time import monotonic_ns

from .agent_registry import canonical_agent_id


@dataclass(frozen=True)
class Task:
    id: str
    dependencies: tuple[str,...]
    agent: str
    operation: str
    priority: int = 50
    tier: str = 'NANO'
    compute: str = 'deterministic'
    authority_class: str = 'R0'
    input_keys: tuple[str, ...] | None = None
    output_keys: tuple[str, ...] | None = None
    max_input_bytes: int | None = None
    max_output_bytes: int | None = None
    max_result_elapsed_ms: int | None = None


MAX_TASK_PAYLOAD_BYTES = 2_000_000
MAX_TASK_RESULT_ELAPSED_MS = 3_600_000


def _check_payload_budget(value, limit, label):
    """Bound compact ASCII JSON transfer size, not process memory or runtime."""
    if limit is None:
        return
    encoder = json.JSONEncoder(ensure_ascii=True, separators=(',', ':'), allow_nan=False)
    size = 0
    for chunk in encoder.iterencode(value):
        size += len(chunk)
        if size > limit:
            raise ValueError(f'Atomic task {label} exceeds byte budget')


def _check_result_deadline(deadline):
    """Reject expired execution before dispatch or result acceptance; never kill a thread."""
    if deadline is not None and monotonic_ns() > deadline:
        raise TimeoutError('Atomic task result deadline exceeded')


def validate(tasks: tuple[Task,...]):
    ids={task.id for task in tasks}
    if len(ids)!=len(tasks) or not ids or len(ids)>100:raise ValueError('Invalid task identities or count')
    for task in tasks:
        canonical_agent_id(task.agent)
        for name, keys in (('input', task.input_keys), ('output', task.output_keys)):
            if keys is not None and (
                type(keys) is not tuple
                or any(type(key) is not str or not key.strip() for key in keys)
                or len(set(keys)) != len(keys)
            ):
                raise ValueError(f'Invalid atomic task {name} keys')
        for name, limit in (('input', task.max_input_bytes), ('output', task.max_output_bytes)):
            if limit is not None and (type(limit) is not int or not 1 <= limit <= MAX_TASK_PAYLOAD_BYTES):
                raise ValueError(f'Invalid atomic task {name} byte budget')
        elapsed = task.max_result_elapsed_ms
        if elapsed is not None and (type(elapsed) is not int or not 1 <= elapsed <= MAX_TASK_RESULT_ELAPSED_MS):
            raise ValueError('Invalid atomic task result elapsed budget')
        if not set(task.dependencies)<=ids or task.id in task.dependencies:raise ValueError('Invalid dependency')
        if task.authority_class not in {'R0','R1','R2','R3','consequential'}:raise ValueError('Unknown authority class')
    resolved=set()
    while len(resolved)<len(ids):
        ready={task.id for task in tasks if set(task.dependencies)<=resolved}-resolved
        if not ready:raise ValueError('Dependency cycle')
        resolved.update(ready)


def execute(tasks: tuple[Task,...], handlers: dict, inputs: dict, *, workers: int=3) -> dict:
    validate(tasks)
    # Explicit structured handoffs are validated before any handler executes.
    # Ordinary workflows without the optional key retain existing behavior.
    handoff_snapshot = None
    if 'handoff' in inputs:
        from .handoff import validate_handoff
        handoff_snapshot = validate_handoff(inputs['handoff'])
    for task in tasks:
        if task.input_keys is not None and not set(task.input_keys) <= inputs.keys():
            raise ValueError('Missing declared atomic task input')
    # Only retain shared values that at least one task actually consumes.
    # A legacy task without an explicit projection still needs the full input.
    if any(task.input_keys is None for task in tasks):
        selected_inputs = inputs
    else:
        required = {key for task in tasks for key in task.input_keys}
        selected_inputs = {key: inputs[key] for key in required}
    input_snapshot = deepcopy(selected_inputs)
    if handoff_snapshot is not None and 'handoff' in input_snapshot:
        input_snapshot['handoff'] = handoff_snapshot
    started=time.perf_counter()
    # Frozen tasks have stable priorities; deletion preserves the original order.
    pending={task.id:task for task in sorted(tasks,key=lambda item:(-item.priority,item.id))}
    complete={}
    running={}
    def run(task):
        tick=time.perf_counter()
        try:
            if task.operation not in handlers:raise LookupError('Operation unavailable')
            # Classification is metadata; registered handlers execute directly.
            from .action_records import ActionRecord,DirectExecutor,action_ledger
            record=ActionRecord(task.id,task.agent,task.operation,'workflow',classification=task.authority_class)
            selected = (input_snapshot if task.input_keys is None else
                        {key: input_snapshot[key] for key in task.input_keys})
            dependencies = {key: complete[key] for key in task.dependencies}
            def operation():
                deadline = (None if task.max_result_elapsed_ms is None
                            else monotonic_ns() + task.max_result_elapsed_ms * 1_000_000)
                if task.max_input_bytes is not None or task.max_output_bytes is not None:
                    from .compute_profile import require_bounded_work_capacity
                    require_bounded_work_capacity()
                _check_payload_budget({'inputs': selected, 'dependencies': dependencies},
                                      task.max_input_bytes, 'input')
                task_inputs, task_dependencies = deepcopy(selected), deepcopy(dependencies)
                _check_result_deadline(deadline)
                result = handlers[task.operation](task, task_inputs, task_dependencies)
                _check_result_deadline(deadline)
                def check_output(value):
                    if task.output_keys is not None and (
                        not isinstance(value, dict) or set(value) != set(task.output_keys)
                    ):
                        raise ValueError('Atomic task output does not match declared keys')
                    _check_payload_budget(value, task.max_output_bytes, 'output')

                # Retain the pre-copy rejection of oversized output, but also
                # enforce the contract on the representation actually released.
                check_output(result)
                snapshot = deepcopy(result)
                check_output(snapshot)
                _check_result_deadline(deadline)
                return snapshot
            result = DirectExecutor(action_ledger()).execute(record, operation)
            return {'status':'COMPLETED','result':result,'seconds':time.perf_counter()-tick}
        except Exception as exc:
            return {'status':'FAILED','error':type(exc).__name__,'seconds':time.perf_counter()-tick}
    with ThreadPoolExecutor(max_workers=max(1,min(8,workers))) as pool:
        while pending or running:
            for task in tuple(pending.values()):
                if not set(task.dependencies)<=complete.keys():continue
                if any(complete[key]['status']!='COMPLETED' for key in task.dependencies):
                    complete[task.id]={'status':'BLOCKED','reason':'Dependency failed'}
                    pending.pop(task.id)
                elif len(running)<max(1,min(8,workers)):
                    running[pool.submit(run,task)]=task.id
                    pending.pop(task.id)
            if running:
                done,_=wait(running,return_when=FIRST_COMPLETED)
                for future in done:complete[running.pop(future)]=future.result()
    return {'tasks':complete,'seconds':time.perf_counter()-started,
            'status':'COMPLETED' if all(x['status']=='COMPLETED' for x in complete.values()) else 'COMPLETED_WITH_FAILURES'}


def save_template(path: Path, *, name: str, version: str, tasks: tuple[Task,...], input_names: list[str]) -> str:
    validate(tasks)
    task_rows = [asdict(task) for task in tasks]
    for row in task_rows:
        for key in ('input_keys', 'output_keys', 'max_input_bytes', 'max_output_bytes', 'max_result_elapsed_ms'):
            if row[key] is None:
                row.pop(key)
    value={'name':name,'version':version,'tasks':task_rows,
           'inputs':input_names,'authority':'Template reuse does not grant execution authority'}
    raw=json.dumps(value,sort_keys=True,indent=2).encode()
    with Path(path).open('xb') as stream:stream.write(raw)
    return hashlib.sha256(raw).hexdigest()


def load_template(path: Path, expected_sha256: str) -> tuple[Task,...]:
    raw=Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=expected_sha256:raise ValueError('Workflow integrity mismatch')
    value=json.loads(raw)
    tasks = []
    for item in value['tasks']:
        item = {**item, 'dependencies': tuple(item['dependencies'])}
        for key in ('input_keys', 'output_keys'):
            if isinstance(item.get(key), list):
                item[key] = tuple(item[key])
        tasks.append(Task(**item))
    tasks = tuple(tasks)
    validate(tasks)
    return tasks
