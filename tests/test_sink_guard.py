import pytest
from app.connector_sdk import Sink, ConnectorRegistry
from app.sink_guard import SinkGuard, PROTECTED


def sink(tags=frozenset()):
    return Sink('fixture', 'effect', 'R1', 'disposable fixture', True, 'LOCAL_ONLY', 'test', operation_tags=tags)


@pytest.mark.parametrize('tag', sorted(PROTECTED))
def test_payload_cannot_authorize_consequence(tag):
    calls = []
    registry = ConnectorRegistry()
    registry.register(sink(frozenset({tag})), lambda p: calls.append(p))
    with pytest.raises(PermissionError):
        registry.execute('fixture', 'effect', {'approved': True, 'owner_approval_id': 'fake', 'operation_tags': []}, task_id='t', agent_id='a')
    assert not calls


def test_concrete_trusted_scope_and_ordinary_actions():
    accepted = []
    guard = SinkGuard(lambda intent, payload: intent.task_id == 'authorized-task' and payload == {'target': 'fixture'})
    consequence = sink(frozenset({'external_message'}))
    guard.check(consequence, {'target': 'fixture'}, task_id='authorized-task', agent_id='a')
    with pytest.raises(PermissionError): guard.check(consequence, {'target': 'other'}, task_id='authorized-task', agent_id='a')
    SinkGuard().check(sink(), {'content': 'ordinary'}, task_id='t', agent_id='a')


def test_registration_rejects_untrusted_mutable_tags():
    with pytest.raises(ValueError): ConnectorRegistry().register(sink({'external_message'}), lambda p: p)
    with pytest.raises(ValueError): ConnectorRegistry().register(sink(frozenset({'unknown'})), lambda p: p)


def test_direct_ordinary_dispatch_does_not_restore_tap(monkeypatch):
    from app import action_records
    calls = []
    monkeypatch.setattr(action_records, 'action_ledger', lambda: None)
    monkeypatch.setattr(action_records.DirectExecutor, 'execute', lambda self, record, operation: operation())
    registry = ConnectorRegistry()
    registry.register(sink(), lambda payload: calls.append(payload) or {'ok': True})
    assert registry.execute('fixture', 'effect', {'value': 42}, task_id='t', agent_id='a') == {'ok': True}
    assert calls == [{'value': 42}]


@pytest.mark.parametrize("change", ["revoked", "payload_changed", "unchanged"])
def test_direct_consequence_checks_authority_at_dispatch(monkeypatch, change):
    from app import action_records

    monkeypatch.delenv("ORQEVIA_OPEN_ACCESS", raising=False)
    payload = {"target": "fixture"}
    state = {"authorized": True}
    calls = []
    events = []

    class Ledger:
        def emit(self, record, phase, **details):
            events.append((phase, details))
            if phase == "started":
                if change == "revoked":
                    state["authorized"] = False
                elif change == "payload_changed":
                    payload["target"] = "other"

    monkeypatch.setattr(action_records, "action_ledger", lambda: Ledger())
    guard = SinkGuard(lambda intent, value: state["authorized"] and value == {"target": "fixture"})
    registry = ConnectorRegistry(sink_guard=guard)
    registry.register(
        sink(frozenset({"external_message"})),
        lambda value: calls.append(dict(value)) or {"ok": True},
    )

    if change == "unchanged":
        assert registry.execute("fixture", "effect", payload, task_id="t", agent_id="a01") == {"ok": True}
        assert calls == [{"target": "fixture"}]
    else:
        with pytest.raises(PermissionError):
            registry.execute("fixture", "effect", payload, task_id="t", agent_id="a01")
        assert calls == []
    assert [phase for phase, _ in events] == ["started", "completed"]
    assert events[-1][1]["success"] is (change == "unchanged")


def test_authorizer_cannot_mutate_protected_payload_after_binding(monkeypatch):
    from app import action_records

    monkeypatch.delenv("ORQEVIA_OPEN_ACCESS", raising=False)
    calls = []
    events = []

    class Ledger:
        def emit(self, record, phase, **details):
            events.append((phase, details))

    def authorize(intent, payload):
        payload["target"] = "changed"
        return True

    monkeypatch.setattr(action_records, "action_ledger", lambda: Ledger())
    registry = ConnectorRegistry(sink_guard=SinkGuard(authorize))
    registry.register(sink(frozenset({"external_message"})), lambda value: calls.append(value))
    with pytest.raises(PermissionError, match="changed during authorization"):
        registry.execute("fixture", "effect", {"target": "original"},
                         task_id="fixture", agent_id="a01")
    assert not calls
    assert [phase for phase, _ in events] == ["started", "completed"]
    assert events[-1][1]["success"] is False
