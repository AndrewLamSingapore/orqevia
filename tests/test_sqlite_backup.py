import hashlib
import sqlite3
from pathlib import Path

import pytest

from scripts.sqlite_backup import (
    backup_one,
    discover_databases,
    integrity_report,
    restore_test,
    run_backup,
    main,
)


def _make_db(path, rows=3):
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("CREATE TABLE parent (id INTEGER PRIMARY KEY, name TEXT NOT NULL)")
        db.execute("CREATE TABLE child (id INTEGER PRIMARY KEY, parent_id INTEGER REFERENCES parent(id))")
        for i in range(rows):
            db.execute("INSERT INTO parent (name) VALUES (?)", (f"row-{i}",))
            db.execute("INSERT INTO child (parent_id) VALUES (?)", (i + 1,))
    return path


def test_integrity_report_reads_tables_and_foreign_keys(tmp_path):
    path = _make_db(tmp_path / "data" / "objectives.db")
    report = integrity_report(path)
    assert report["integrity"] == "ok"
    assert report["foreign_key_violations"] == 0
    assert set(report["tables"]) == {"parent", "child"}
    assert report["row_counts"] == {"parent": 3, "child": 3}


def test_backup_preserves_rows_and_hashes(tmp_path):
    source = _make_db(tmp_path / "data" / "objectives.db")
    result = backup_one(source, tmp_path / "backups")
    backup = Path(result["backup"])
    assert backup.is_file()
    assert result["integrity"] == "ok"
    digest = hashlib.sha256()
    with backup.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    assert result["sha256"] == digest.hexdigest()
    with sqlite3.connect(backup) as db:
        count = db.execute("SELECT COUNT(*) FROM parent").fetchone()[0]
    assert count == 3


def test_restore_test_round_trips_row_counts(tmp_path):
    source = _make_db(tmp_path / "data" / "objectives.db", rows=5)
    result = backup_one(source, tmp_path / "backups")
    restored = restore_test(result["backup"], expected_row_counts={"parent": 5, "child": 5})
    assert restored["status"] == "PASS"
    assert restored["row_counts_match"] is True


def test_discover_databases_skips_wal_sidecars(tmp_path):
    root = tmp_path / "data"
    root.mkdir()
    (root / "a.db").write_bytes(b"")
    (root / "a.db-wal").write_bytes(b"")
    (root / "a.db-shm").write_bytes(b"")
    (root / "b.db").write_bytes(b"")
    assert [p.name for p in discover_databases(root)] == ["a.db", "b.db"]


def test_run_backup_produces_manifest(tmp_path):
    _make_db(tmp_path / "data" / "objectives.db")
    _make_db(tmp_path / "data" / "compute-queue.db")
    manifest = run_backup(tmp_path / "data", tmp_path / "backups")
    assert manifest["database_count"] == 2
    assert all(item["integrity"] == "ok" for item in manifest["databases"])


def test_restore_row_mismatch_is_a_failure_and_retained_copy_is_preserved(tmp_path):
    source = _make_db(tmp_path / "snapshot.db")
    destination = tmp_path / "retained-restore.db"
    before = source.read_bytes()
    result = restore_test(source, expected_row_counts={"parent": 4, "child": 4}, destination=destination)
    assert result["integrity"] == "ok"
    assert result["row_counts_match"] is False
    assert result["status"] == "FAIL"
    assert destination.is_file() and source.read_bytes() == before
    restored_bytes = destination.read_bytes()
    with pytest.raises(FileExistsError):
        restore_test(source, destination=destination)
    assert destination.read_bytes() == restored_bytes


def test_foreign_key_violation_fails_restore_and_cli(tmp_path):
    source = _make_db(tmp_path / "broken.db")
    with sqlite3.connect(source) as db:
        db.execute("INSERT INTO child(parent_id) VALUES(9999)")
    assert restore_test(source)["status"] == "FAIL"
    assert main(["verify", str(source)]) == 1
    assert main(["restore-test", str(source)]) == 1


def test_backup_never_overwrites_existing_recovery_copy(tmp_path, monkeypatch):
    source = _make_db(tmp_path / "source.db")
    monkeypatch.setattr("scripts.sqlite_backup._utc_stamp", lambda: "fixed-checkpoint")
    first = backup_one(source, tmp_path / "backups")
    saved = Path(first["backup"]).read_bytes()
    with pytest.raises(FileExistsError):
        backup_one(source, tmp_path / "backups")
    assert Path(first["backup"]).read_bytes() == saved


def test_manifest_checksum_and_counts_verified_before_restore(tmp_path):
    source = _make_db(tmp_path / "data" / "source.db")
    result = backup_one(source, tmp_path / "backups")
    assert result["status"] == "PASS"
    assert result["foreign_key_violations"] == 0
    assert result["row_counts"] == {"parent": 3, "child": 3}
    destination = tmp_path / "restore.db"
    denied = restore_test(result["backup"], destination=destination, expected_sha256="0" * 64)
    assert denied["reason"] == "CHECKSUM_MISMATCH"
    assert not destination.exists()
    invalid = restore_test(result["backup"], expected_sha256="invalid")
    assert invalid["reason"] == "INVALID_EXPECTED_SHA256"
    restored = restore_test(
        result["backup"],
        destination=destination,
        expected_row_counts=result["row_counts"],
        expected_sha256=result["sha256"],
    )
    assert restored["status"] == "PASS"


def test_verified_restore_binds_checksum_to_actual_bytes(tmp_path, monkeypatch):
    from scripts import sqlite_backup

    source = _make_db(tmp_path / "approved.db")
    alternate = _make_db(tmp_path / "alternate.db")
    with sqlite3.connect(alternate) as db:
        db.execute("UPDATE parent SET name = 'substituted'")
    original = source.read_bytes()
    expected = hashlib.sha256(original).hexdigest()
    real_copy = sqlite_backup._copy_database

    def switch_path_before_sqlite_open(path, destination):
        alternate.replace(source)
        return real_copy(path, destination)

    monkeypatch.setattr(sqlite_backup, "_copy_database", switch_path_before_sqlite_open)
    destination = tmp_path / "restored.db"
    result = restore_test(source, destination=destination, expected_sha256=expected,
                          expected_row_counts={"parent": 3, "child": 3})
    assert result["status"] == "PASS"
    with sqlite3.connect(destination) as db:
        assert db.execute("SELECT name FROM parent ORDER BY id").fetchall() == [
            ("row-0",), ("row-1",), ("row-2",)
        ]
    assert source.read_bytes() != original


@pytest.mark.parametrize("value", [True, 123, [], b"0" * 64])
def test_verified_restore_rejects_non_text_digest(tmp_path, value):
    source = _make_db(tmp_path / "source.db")
    destination = tmp_path / "restored.db"
    result = restore_test(source, destination=destination, expected_sha256=value)
    assert result["reason"] == "INVALID_EXPECTED_SHA256"
    assert not destination.exists()


def test_empty_backup_is_not_accepted(tmp_path):
    data = tmp_path / "empty"
    data.mkdir()
    assert run_backup(data, tmp_path / "backup")["status"] == "FAIL"
    assert main(["backup", str(data), "--backup-dir", str(tmp_path / "backup")]) == 1


def test_backup_with_broken_foreign_keys_fails_manifest(tmp_path):
    source = _make_db(tmp_path / "data" / "source.db")
    with sqlite3.connect(source) as db:
        db.execute("INSERT INTO child(parent_id) VALUES(9999)")
    report = run_backup(source.parent, tmp_path / "backups")
    assert report["status"] == "FAIL"
    assert report["databases"][0]["foreign_key_violations"] == 1
    assert report["scope"] == "PER_DATABASE_SNAPSHOT_NOT_CROSS_DATABASE_ATOMIC"


def test_explicit_nested_inventory_preserves_paths_and_verifies_restores(tmp_path):
    data = tmp_path / "data"
    _make_db(data / "backend" / "state.db", rows=2)
    _make_db(data / "interface" / "state.db", rows=5)
    report = run_backup(data, tmp_path / "backup",
                        inventory=["backend/state.db", "interface/state.db"],
                        verify_restores=True)
    assert report["status"] == "PASS"
    assert report["scope"] == "PER_DATABASE_SNAPSHOT_NOT_CROSS_DATABASE_ATOMIC"
    assert [r["restore_status"] for r in report["databases"]] == ["PASS", "PASS"]
    assert [r["row_counts"]["parent"] for r in report["databases"]] == [2, 5]
    assert len({r["backup"] for r in report["databases"]}) == 2


@pytest.mark.parametrize("inventory", [["../outside.db"], ["state.db", "state.db"]])
def test_explicit_inventory_rejects_escape_and_duplicate(tmp_path, inventory):
    data = tmp_path / "data"
    _make_db(data / "state.db")
    _make_db(tmp_path / "outside.db")
    with pytest.raises(ValueError):
        run_backup(data, tmp_path / "backup", inventory=inventory)
    assert not (tmp_path / "backup").exists()


@pytest.mark.parametrize("inventory", [None, ["state.db"]])
def test_backup_destination_cannot_be_nested_in_source(tmp_path, inventory):
    data = tmp_path / "data"
    _make_db(data / "state.db")
    with pytest.raises(ValueError, match="outside the source"):
        run_backup(data, data / "backups", inventory=inventory)
    assert not (data / "backups").exists()


def test_default_discovery_rejects_database_symlink_outside_source(tmp_path):
    data = tmp_path / "data"
    _make_db(data / "state.db")
    outside = _make_db(tmp_path / "outside.db")
    try:
        (data / "escape.db").symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation not available")
    with pytest.raises(ValueError, match="Invalid or duplicate"):
        run_backup(data, tmp_path / "backups")
    assert not (tmp_path / "backups").exists()


def test_nested_backup_rejects_destination_symlink_before_any_copy(tmp_path):
    data = tmp_path / "data"
    _make_db(data / "state.db")
    _make_db(data / "nested" / "state.db")
    output = tmp_path / "backups"
    output.mkdir()
    try:
        (output / "nested").symlink_to(data, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("directory symlink creation not available")
    with pytest.raises(ValueError, match="escapes the approved recovery tree"):
        run_backup(data, output, inventory=["state.db", "nested/state.db"])
    assert not list(data.glob("*.bak"))
    assert not list(output.glob("*.bak"))


@pytest.mark.parametrize("restore", [False, True])
def test_failed_copy_never_publishes_partial_recovery_file(tmp_path, monkeypatch, restore):
    source = _make_db(tmp_path / "source.db")
    output = tmp_path / "recovery"
    monkeypatch.setattr("scripts.sqlite_backup._utc_stamp", lambda: "fixed")
    original = sqlite3.connect
    before = source.read_bytes()

    class Interrupted:
        def backup(self, target):
            target.execute("CREATE TABLE partial_copy (id INTEGER)")
            target.commit()
            raise sqlite3.OperationalError("interrupted backup")

        def close(self):
            pass

    def connect(path, *args, **kwargs):
        if kwargs.get("uri"):
            return Interrupted()
        return original(path, *args, **kwargs)

    monkeypatch.setattr("scripts.sqlite_backup.sqlite3.connect", connect)
    with pytest.raises(sqlite3.OperationalError, match="interrupted backup"):
        if restore:
            restore_test(source, destination=output / "restored.db")
        else:
            backup_one(source, output)
    assert not list(output.iterdir())
    assert source.read_bytes() == before


@pytest.mark.parametrize("restore", [False, True])
def test_recovery_publication_never_replaces_concurrent_destination(tmp_path, monkeypatch, restore):
    import os

    source = _make_db(tmp_path / "source.db")
    output = tmp_path / "recovery"
    destination = output / ("restored.db" if restore else "source.db.fixed.bak")
    monkeypatch.setattr("scripts.sqlite_backup._utc_stamp", lambda: "fixed")
    original_link = os.link
    before = source.read_bytes()

    def concurrent_link(staged, target):
        Path(target).write_bytes(b"existing recovery")
        original_link(staged, target)

    monkeypatch.setattr("scripts.sqlite_backup.os.link", concurrent_link)
    with pytest.raises(FileExistsError):
        if restore:
            restore_test(source, destination=destination)
        else:
            backup_one(source, output)
    assert destination.read_bytes() == b"existing recovery"
    assert list(output.iterdir()) == [destination]
    assert source.read_bytes() == before


def test_recovery_set_requires_all_pinned_inventory_and_restores_each(tmp_path):
    import json
    from scripts.sqlite_backup import verify_recovery_set

    root, backup = tmp_path / "source", tmp_path / "backup"
    names = ["a.db", "nested/b.db"]
    for name in names:
        _make_db(root / name)
    manifest = run_backup(root, backup, inventory=names, verify_restores=True)
    path = tmp_path / "manifest.json"

    def verify(value, inventory=names, digest=None):
        raw = json.dumps(value).encode()
        path.write_bytes(raw)
        return verify_recovery_set(path, backup, inventory=inventory,
                                   expected_sha256=digest or hashlib.sha256(raw).hexdigest())

    good = verify(manifest)
    assert good["status"] == "PASS"
    assert len(good["restored"]) == 2
    foreign_manifest = {**manifest, "databases": [
        {**row, "backup": "C:\\recovery\\" + Path(row["backup"]).name}
        for row in manifest["databases"]
    ]}
    assert verify(foreign_manifest)["status"] == "PASS"
    assert verify(manifest, inventory=["C:a.db", "nested/b.db"])["status"] == "FAIL"
    assert verify(manifest, inventory=["a.db", "nested\\b.db"])["status"] == "FAIL"
    assert verify(manifest, inventory=["a.db"])["status"] == "FAIL"
    assert verify(manifest, inventory=["a.db", "a.db"])["status"] == "FAIL"
    assert verify(manifest, digest="0" * 64)["status"] == "FAIL"
    assert verify({**manifest, "database_count": True})["status"] == "FAIL"
    assert verify({**manifest, "databases": [manifest["databases"][0]] * 2})["status"] == "FAIL"
    bad_rows = [dict(row) for row in manifest["databases"]]
    bad_rows[0]["row_counts"] = {"parent": True, "child": 3}
    assert verify({**manifest, "databases": bad_rows})["status"] == "FAIL"
    Path(manifest["databases"][1]["backup"]).write_bytes(b"tampered")
    bad = verify(manifest)
    assert bad["status"] == "FAIL"
    assert bad["restored"][-1]["status"] == "FAIL"
    assert integrity_report(root / names[1])["integrity"] == "ok"


def test_backup_inventory_rejects_hard_link_alias_before_copy(tmp_path):
    import os

    root = tmp_path / "source"
    first = _make_db(root / "a.db")
    try:
        os.link(first, root / "b.db")
    except (OSError, NotImplementedError):
        pytest.skip("hard links unavailable")
    output = tmp_path / "backup"
    with pytest.raises(ValueError, match="Invalid or duplicate"):
        run_backup(root, output, inventory=["a.db", "b.db"])
    assert not output.exists()


def test_recovery_set_rejects_hard_link_alias_even_with_pinned_manifest(tmp_path):
    import json
    import os
    from scripts.sqlite_backup import verify_recovery_set

    root, output = tmp_path / "source", tmp_path / "backup"
    names = ["a.db", "b.db"]
    for name in names:
        _make_db(root / name)
    manifest = run_backup(root, output, inventory=names)
    first, second = [Path(row["backup"]) for row in manifest["databases"]]
    second.unlink()
    try:
        os.link(first, second)
    except (OSError, NotImplementedError):
        pytest.skip("hard links unavailable")
    manifest["databases"][1]["sha256"] = manifest["databases"][0]["sha256"]
    raw = json.dumps(manifest).encode()
    path = tmp_path / "manifest.json"
    path.write_bytes(raw)
    result = verify_recovery_set(path, output, inventory=names, expected_sha256=hashlib.sha256(raw).hexdigest())
    assert result["status"] == "FAIL"
    assert result["reason"] == "INVALID_RECOVERY_SET"
    assert result["restored"] == []
