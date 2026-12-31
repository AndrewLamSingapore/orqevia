import pytest

from app.failsafe import Failsafe, FailsafeError


def test_freeze_blocks_consequential_execution(tmp_path):
    fs = Failsafe(tmp_path / "fs.db")
    fs.assert_consequential_execution_allowed()
    fs.freeze(reason="authority unavailable")
    with pytest.raises(PermissionError):
        fs.assert_consequential_execution_allowed()


def test_freeze_survives_restart(tmp_path):
    path = tmp_path / "fs.db"
    Failsafe(path).freeze(reason="control plane unknown")
    restored = Failsafe(path)
    assert restored.snapshot().state == "EXECUTION_FREEZE"
    with pytest.raises(PermissionError):
        restored.assert_consequential_execution_allowed()


def test_recovery_cannot_skip_validation(tmp_path):
    fs = Failsafe(tmp_path / "fs.db")
    fs.freeze(reason="test")
    with pytest.raises(FailsafeError):
        fs.validate_recovery(checks_passed=True, reason="bad shortcut", changed_by="operator", owner_approval_id="x")


def test_failed_validation_returns_to_containment(tmp_path):
    fs = Failsafe(tmp_path / "fs.db")
    fs.freeze(reason="test")
    fs.request_recovery(reason="fault cleared", changed_by="operator")
    fs.begin_validation(reason="run acceptance", changed_by="operator")
    result = fs.validate_recovery(checks_passed=False, reason="acceptance failed", changed_by="operator")
    assert result.state == "CONTAINED"


def test_successful_recovery_requires_owner_approval(tmp_path):
    fs = Failsafe(tmp_path / "fs.db")
    fs.freeze(reason="test")
    fs.request_recovery(reason="fault cleared", changed_by="operator")
    fs.begin_validation(reason="run acceptance", changed_by="operator")
    with pytest.raises(FailsafeError):
        fs.validate_recovery(checks_passed=True, reason="checks green", changed_by="operator")
    result = fs.validate_recovery(checks_passed=True, reason="checks green", changed_by="operator", owner_approval_id="owner-acceptance-001")
    assert result.state == "NOMINAL"


def test_hard_lock_is_not_downgraded_by_watchdog(tmp_path):
    fs = Failsafe(tmp_path / "fs.db")
    fs.freeze(reason="invariant violation", hard=True)
    assert fs.degrade(reason="later minor fault").state == "HARD_LOCK"
    assert fs.contain(reason="later containment").state == "HARD_LOCK"


@pytest.mark.parametrize('state', ['EXECUTION_FREEZE', 'CONTAINED', 'RECOVERY_PENDING', 'VALIDATION', 'HARD_LOCK'])
def test_watchdog_degradation_cannot_release_frozen_execution(tmp_path, state):
    fs = Failsafe(tmp_path / 'fs.db')
    frozen = fs._transition(state, reason='fixture containment', changed_by='fixture')
    result = fs.degrade(reason='less severe observation')
    assert result == frozen
    with pytest.raises(PermissionError):
        fs.assert_consequential_execution_allowed()


def test_stale_watchdog_snapshot_cannot_overwrite_new_freeze(tmp_path, monkeypatch):
    fs = Failsafe(tmp_path / 'fs.db')
    snapshot = fs.snapshot
    def stale_snapshot():
        previous = snapshot()
        fs.freeze(reason='new hard lock', hard=True)
        return previous
    monkeypatch.setattr(fs, 'snapshot', stale_snapshot)
    assert fs.degrade(reason='stale minor fault').state == 'HARD_LOCK'
    assert snapshot().state == 'HARD_LOCK'


def test_soft_freeze_does_not_downgrade_hard_lock(tmp_path):
    fs = Failsafe(tmp_path / 'fs.db')
    locked = fs.freeze(reason='hard lock', hard=True)
    assert fs.freeze(reason='later soft freeze') == locked


@pytest.mark.parametrize('operation', ['begin', 'complete'])
def test_stale_recovery_cannot_overwrite_new_hard_lock(tmp_path, monkeypatch, operation):
    fs = Failsafe(tmp_path / 'fs.db')
    fs.freeze(reason='initial freeze')
    fs.request_recovery(reason='request', changed_by='fixture')
    if operation == 'complete':
        fs.begin_validation(reason='validation', changed_by='fixture')
    snapshot = fs.snapshot
    def stale_snapshot():
        previous = snapshot()
        fs.freeze(reason='new independent fault', hard=True)
        return previous
    monkeypatch.setattr(fs, 'snapshot', stale_snapshot)
    with pytest.raises(FailsafeError, match='changed'):
        if operation == 'begin':
            fs.begin_validation(reason='stale validation', changed_by='fixture')
        else:
            fs.validate_recovery(checks_passed=True, reason='stale completion', changed_by='fixture', owner_approval_id='fixture-owner')
    assert snapshot().state == 'HARD_LOCK'


def test_owned_connections_close_after_init_reads_transitions_and_failure(tmp_path, monkeypatch):
    import sqlite3
    opened = []
    connect = Failsafe.connect
    def tracked(self):
        db = connect(self)
        opened.append(db)
        return db
    monkeypatch.setattr(Failsafe, 'connect', tracked)
    try:
        fs = Failsafe(tmp_path / 'fs.db')
        fs.snapshot()
        fs.freeze(reason='fixture')
        with connect(fs) as db:
            db.execute('DROP TABLE failsafe_state')
        db.close()
        with pytest.raises(FailsafeError):
            fs.snapshot()
        for db in opened:
            with pytest.raises(sqlite3.ProgrammingError):
                db.execute('SELECT 1')
    finally:
        for db in opened:
            db.close()


def test_stale_success_cannot_clear_a_new_generation_of_validation(tmp_path, monkeypatch):
    fs = Failsafe(tmp_path / 'fs.db')
    fs.freeze(reason='old fault')
    fs.request_recovery(reason='old request', changed_by='fixture')
    fs.begin_validation(reason='old validation', changed_by='fixture')
    snapshot = fs.snapshot
    old = snapshot()
    fs.freeze(reason='new fault', hard=True)
    fs.request_recovery(reason='new request', changed_by='fixture')
    current = fs.begin_validation(reason='new validation', changed_by='fixture')
    monkeypatch.setattr(fs, 'snapshot', lambda: old)
    with pytest.raises(FailsafeError, match='changed'):
        fs.validate_recovery(checks_passed=True, reason='old checks', changed_by='fixture', owner_approval_id='fixture-owner')
    assert snapshot() == current
    assert current.execution_frozen


def test_failed_event_write_rolls_back_state_and_generation(tmp_path):
    from contextlib import closing
    fs = Failsafe(tmp_path / 'fs.db')
    fs.freeze(reason='existing freeze')
    before = fs.snapshot()
    with closing(fs.connect()) as db, db:
        db.execute("CREATE TRIGGER reject_event BEFORE INSERT ON failsafe_events BEGIN SELECT RAISE(ABORT,'fixture failure'); END")
    with pytest.raises(FailsafeError, match='could not be recorded'):
        fs.freeze(reason='later fault', hard=True)
    assert fs.snapshot() == before
    with pytest.raises(PermissionError):
        fs.assert_consequential_execution_allowed()


@pytest.mark.parametrize('checks', ['false', 'true', 1, 0, None, [], {}])
def test_recovery_requires_an_actual_boolean_result(tmp_path, checks):
    fs = Failsafe(tmp_path / 'fs.db')
    fs.freeze(reason='fault')
    fs.request_recovery(reason='request', changed_by='fixture')
    fs.begin_validation(reason='validation', changed_by='fixture')
    before = fs.snapshot()
    with pytest.raises(FailsafeError, match='boolean'):
        fs.validate_recovery(checks_passed=checks, reason='untyped result', changed_by='fixture', owner_approval_id='fixture-owner')
    assert fs.snapshot() == before


@pytest.mark.parametrize('generation', [-1, 1.5, 'invalid'])
def test_corrupt_persisted_generation_fails_closed(tmp_path, generation):
    from contextlib import closing
    fs = Failsafe(tmp_path / 'fs.db')
    with closing(fs.connect()) as db, db:
        db.execute('UPDATE failsafe_state SET generation=? WHERE singleton=1', (generation,))
    with pytest.raises(FailsafeError, match='invalid'):
        fs.snapshot()
    with pytest.raises(FailsafeError):
        fs.assert_consequential_execution_allowed()


def test_exhausted_generation_has_controlled_failure(tmp_path):
    from contextlib import closing
    fs = Failsafe(tmp_path / 'fs.db')
    fs.freeze(reason='existing freeze')
    with closing(fs.connect()) as db, db:
        db.execute('UPDATE failsafe_state SET generation=? WHERE singleton=1', (2**63-1,))
    before = fs.snapshot()
    with pytest.raises(FailsafeError, match='generation'):
        fs.freeze(reason='new fault')
    assert fs.snapshot() == before
    with pytest.raises(PermissionError):
        fs.assert_consequential_execution_allowed()
