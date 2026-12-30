from contextlib import closing
import sqlite3

import pytest

from app.contribution_ledger import ContributionLedger


def test_record_totals_and_recent(tmp_path):
    ledger = ContributionLedger(tmp_path / "ledger.db")
    ledger.record("a01", "sweep_round", 1, {"round": 1}, source_revision="b3ae4211")
    ledger.record("a01", "finding_reported", 3)
    totals = {row["contributor"]: row["units"] for row in ledger.totals()}
    assert totals["a01"] == 4
    assert len(ledger.recent(10)) == 2


def test_validation(tmp_path):
    ledger = ContributionLedger(tmp_path / "ledger.db")
    with pytest.raises(ValueError):
        ledger.record("", "sweep_round")
    with pytest.raises(ValueError):
        ledger.record("a01", "bad kind!")
    with pytest.raises(ValueError):
        ledger.record("a01", "sweep_round", 0)


@pytest.mark.parametrize("units", [True, False, 1.0, "1", None, -1, 0, 1000001])
def test_invalid_counts_do_not_create_contributions(tmp_path, units):
    ledger = ContributionLedger(tmp_path / "ledger.db")
    with pytest.raises(ValueError, match="bounded units"):
        ledger.record("a01", "sweep_round", units)
    assert ledger.totals() == []
    assert ledger.recent() == []


def test_every_owned_connection_is_closed_after_success(tmp_path, monkeypatch):
    from app import contribution_ledger

    connections = []
    original = contribution_ledger.connect_rows

    def tracked(*args, **kwargs):
        db = original(*args, **kwargs)
        connections.append(db)
        return db

    monkeypatch.setattr(contribution_ledger, "connect_rows", tracked)
    path = tmp_path / "ledger.db"
    ledger = ContributionLedger(path)
    ledger.record("a01", "sweep_round", 1000000)
    assert ledger.totals()[0]["units"] == 1000000
    assert len(ledger.recent()) == 1
    assert len(connections) == 4
    for db in connections:
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            db.execute("SELECT 1")
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


@pytest.mark.parametrize("operation", ["initialize", "record", "totals", "recent"])
def test_owned_connections_close_when_database_work_fails(tmp_path, monkeypatch, operation):
    from app import contribution_ledger

    path = tmp_path / "ledger.db"
    ledger = ContributionLedger(path)
    with closing(sqlite3.connect(path)) as db, db:
        if operation == "record":
            db.execute("""CREATE TRIGGER reject_fixture BEFORE INSERT ON contributions
                          BEGIN SELECT RAISE(ABORT, 'fixture rejection'); END""")
        elif operation != "initialize":
            db.execute("DROP TABLE contributions")
    connections = []
    original = contribution_ledger.connect_rows

    def tracked(*args, **kwargs):
        db = original(*args, **kwargs)
        connections.append(db)
        return db

    monkeypatch.setattr(contribution_ledger, "connect_rows", tracked)
    if operation == "initialize":
        monkeypatch.setattr(contribution_ledger, "_SCHEMA", "invalid fixture SQL")
    with pytest.raises(sqlite3.Error):
        if operation == "initialize":
            ContributionLedger(path)
        elif operation == "record":
            ledger.record("a01", "sweep_round")
        else:
            getattr(ledger, operation)()
    assert len(connections) == 1
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        connections[0].execute("SELECT 1")
    if operation == "record":
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("SELECT COUNT(*) FROM contributions").fetchone()[0] == 0
            assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
