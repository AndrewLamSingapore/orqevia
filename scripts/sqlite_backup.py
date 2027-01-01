"""Verified SQLite backup, integrity verification and restore testing.

Non-destructive by construction: backups use SQLite's online backup API with a
read-only source connection, verification opens databases read-only, and
restore testing writes into a scratch file so no live database is mutated.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path, PureWindowsPath


def _utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_only_uri(path: Path) -> str:
    return path.resolve().as_uri() + "?mode=ro"


def discover_databases(data_dir: str | Path) -> list[Path]:
    root = Path(data_dir)
    if not root.is_dir():
        return []
    return sorted(
        path
        for path in root.glob("*.db")
        if not path.name.endswith(("-wal", "-shm", "-journal"))
    )


def integrity_report(db_path: str | Path) -> dict:
    path = Path(db_path)
    with closing(sqlite3.connect(_read_only_uri(path), uri=True, timeout=5)) as db:
        db.execute("BEGIN")
        integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
        violations = db.execute("PRAGMA foreign_key_check").fetchall()
        tables = sorted(
            row[0]
            for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        )
        row_counts = {
            table: db.execute('SELECT COUNT(*) FROM "' + table.replace('"', '""') + '"').fetchone()[0]
            for table in tables
        }
    return {
        "db": str(path),
        "integrity": str(integrity),
        "foreign_key_violations": len(violations),
        "tables": tables,
        "row_counts": row_counts,
    }


def _copy_database(source: Path, destination: Path) -> None:
    """Publish a completed SQLite copy without replacing an existing path."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(str(destination))
    # Stage on the same filesystem; SQLite must never open the final pathname
    # for writing. A failed copy leaves no final recovery artifact.
    with tempfile.TemporaryDirectory(prefix=".sqlite-copy-", dir=destination.parent) as tmp:
        staged = Path(tmp) / "copy.db"
        fd = os.open(staged, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        with closing(sqlite3.connect(_read_only_uri(source), uri=True, timeout=20)) as live:
            with closing(sqlite3.connect(staged)) as target:
                live.backup(target)
        # Publish exclusively. Unsupported filesystems fail closed.
        os.link(staged, destination)


def backup_one(src: str | Path, backup_dir: str | Path) -> dict:
    source = Path(src)
    dest_dir = Path(backup_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{source.name}.{_utc_stamp()}.bak"
    _copy_database(source, dest)
    report = integrity_report(dest)
    return {
        "source": str(source),
        "backup": str(dest),
        "sha256": _sha256(dest),
        "integrity": report["integrity"],
        "foreign_key_violations": report["foreign_key_violations"],
        "row_counts": report["row_counts"],
        "status": "PASS" if report["integrity"] == "ok" and report["foreign_key_violations"] == 0 else "FAIL",
    }


def restore_test(
    backup_path: str | Path,
    expected_row_counts: dict | None = None,
    *,
    destination: str | Path | None = None,
    expected_sha256: str | None = None,
) -> dict:
    backup = Path(backup_path)
    if not backup.is_file():
        return {"backup": str(backup), "status": "MISSING"}
    if expected_sha256 is not None and (
        type(expected_sha256) is not str or not re.fullmatch(r"[0-9a-f]{64}", expected_sha256)
    ):
        return {"backup": str(backup), "status": "FAIL", "reason": "INVALID_EXPECTED_SHA256"}

    def restore_into(source: Path, restored: Path) -> dict:
        _copy_database(source, restored)
        report = integrity_report(restored)
        if expected_row_counts is not None:
            report["row_counts_match"] = report["row_counts"] == expected_row_counts
        passed = report["integrity"] == "ok" and report["foreign_key_violations"] == 0
        report["status"] = "PASS" if passed and report.get("row_counts_match", True) else "FAIL"
        return report

    def restore_from(source: Path) -> dict:
        if destination is not None:
            return restore_into(source, Path(destination))
        with tempfile.TemporaryDirectory(prefix="orqevia-restore-test-") as tmp:
            return restore_into(source, Path(tmp) / "restored.db")

    if expected_sha256 is None:
        return restore_from(backup)

    # Verify the exact bytes that SQLite will reopen, not a pathname that can
    # change after hashing. The private staging directory also excludes any
    # unverified source WAL/journal sidecars. Online backups are standalone
    # database snapshots; an unverified live WAL is not part of the digest.
    with tempfile.TemporaryDirectory(prefix="orqevia-verified-backup-") as tmp:
        staged = Path(tmp) / "verified.db"
        digest = hashlib.sha256()
        fd = os.open(staged, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "wb") as target, backup.open("rb") as source:
            for chunk in iter(lambda: source.read(1 << 20), b""):
                digest.update(chunk)
                target.write(chunk)
        if digest.hexdigest() != expected_sha256:
            return {"backup": str(backup), "status": "FAIL", "reason": "CHECKSUM_MISMATCH"}
        return restore_from(staged)


def run_backup(
    data_dir: str | Path, backup_dir: str | Path, *,
    inventory: list[str] | None = None, verify_restores: bool = False,
) -> dict:
    root = Path(data_dir).resolve()
    output = Path(backup_dir).resolve()
    if output == root or root in output.parents:
        raise ValueError("Backup destination must be outside the source data tree")
    items = ([p.name for p in discover_databases(root)] if inventory is None else inventory)
    sources = []
    seen = set()
    source_identities = set()
    for item in items:
        rel = Path(item)
        if rel.is_absolute() or ".." in rel.parts or rel.suffix != ".db":
            raise ValueError("Inventory must contain relative SQLite .db paths")
        source = (root / rel).resolve(strict=True)
        if root not in source.parents or not source.is_file() or source in seen:
            raise ValueError("Invalid or duplicate SQLite inventory entry")
        identity = source.stat()
        file_id = (identity.st_dev, identity.st_ino)
        if file_id in source_identities:
            raise ValueError("Invalid or duplicate SQLite inventory entry")
        source_identities.add(file_id)
        seen.add(source)
        destination = (output / rel.parent).resolve()
        if (destination != output and output not in destination.parents) or (
            destination == root or root in destination.parents
        ):
            raise ValueError("Backup subdirectory escapes the approved recovery tree")
        sources.append((source, rel, destination))
    databases = []
    for source, rel, destination in sources:
        result = backup_one(source, destination)
        result["relative_source"] = rel.as_posix()
        if verify_restores and result["status"] == "PASS":
            restored = restore_test(result["backup"], result["row_counts"],
                                    expected_sha256=result["sha256"])
            result["restore_status"] = restored["status"]
            if restored["status"] != "PASS":
                result["status"] = "FAIL"
        databases.append(result)
    manifest = {
        "at_utc": datetime.now(timezone.utc).isoformat(),
        "source_data_dir": str(Path(data_dir).resolve()),
        "backup_dir": str(Path(backup_dir).resolve()),
        "database_count": len(databases),
        "status": "PASS" if databases and all(item["status"] == "PASS" for item in databases) else "FAIL",
        "scope": "PER_DATABASE_SNAPSHOT_NOT_CROSS_DATABASE_ATOMIC",
        "databases": databases,
    }
    return manifest


def verify_recovery_set(manifest_path: str | Path, backup_root: str | Path, *,
                        expected_sha256: str, inventory: list[str]) -> dict:
    """Restore every independently expected store into a disposable workspace.

    The pinned manifest proves byte identity, not trusted authorship. This
    verifies per-store snapshots as a set, not cross-database atomicity,
    application behavior, or whole-workspace recovery.
    """
    from app.deterministic_ops import parse_strict_json

    result = {"status": "FAIL", "scope": "COMPLETE_INVENTORY_PER_DATABASE_RESTORE_NOT_ATOMIC",
              "restored": []}
    try:
        if type(expected_sha256) is not str or not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
            raise ValueError("invalid manifest hash")
        if type(inventory) is not list or not inventory or len(inventory) > 256:
            raise ValueError("explicit bounded inventory required")

        def relative(value):
            if type(value) is not str:
                raise ValueError("invalid inventory path")
            path = Path(value)
            if (path.is_absolute() or PureWindowsPath(value).drive or "\\" in value
                    or ".." in path.parts or path.suffix != ".db" or path.as_posix() != value):
                raise ValueError("invalid inventory path")
            return path

        expected = {relative(item) for item in inventory}
        if len(expected) != len(inventory):
            raise ValueError("duplicate inventory")
        with Path(manifest_path).open("rb") as stream:
            raw = stream.read(2_000_001)
        if len(raw) > 2_000_000 or hashlib.sha256(raw).hexdigest() != expected_sha256:
            raise ValueError("manifest digest mismatch")
        manifest = parse_strict_json(raw)
        if (type(manifest) is not dict or manifest.get("status") != "PASS"
                or manifest.get("scope") != "PER_DATABASE_SNAPSHOT_NOT_CROSS_DATABASE_ATOMIC"
                or type(manifest.get("database_count")) is not int
                or manifest["database_count"] != len(expected)
                or type(manifest.get("databases")) is not list
                or len(manifest["databases"]) != len(expected)):
            raise ValueError("manifest inventory mismatch")
        root = Path(backup_root).resolve(strict=True)
        items = {}
        artifacts = set()
        artifact_identities = set()
        for row in manifest["databases"]:
            if type(row) is not dict or row.get("status") != "PASS":
                raise ValueError("invalid database receipt")
            rel = relative(row.get("relative_source"))
            if rel not in expected or rel in items:
                raise ValueError("missing, duplicate or unexpected store")
            # Manifest absolute paths may belong to the original machine.
            backup_name = row["backup"]
            if type(backup_name) is not str or not backup_name:
                raise ValueError("invalid backup filename")
            name = PureWindowsPath(backup_name).name if "\\" in backup_name else Path(backup_name).name
            if not re.fullmatch(re.escape(rel.name) + r"\.\d{8}T\d{6}Z\.bak", name):
                raise ValueError("invalid backup filename")
            artifact = (root / rel.parent / name).resolve(strict=True)
            if root not in artifact.parents or artifact in artifacts or not artifact.is_file():
                raise ValueError("backup path escapes or aliases another store")
            identity = artifact.stat()
            file_id = (identity.st_dev, identity.st_ino)
            if file_id in artifact_identities:
                raise ValueError("backup path escapes or aliases another store")
            artifact_identities.add(file_id)
            digest = row.get("sha256")
            counts = row.get("row_counts")
            if (type(digest) is not str or not re.fullmatch(r"[0-9a-f]{64}", digest)
                    or type(counts) is not dict or not counts
                    or any(type(key) is not str or not key or type(count) is not int or count < 0
                           for key, count in counts.items())):
                raise ValueError("invalid backup digest or row counts")
            artifacts.add(artifact)
            items[rel] = (artifact, digest, counts)
        with tempfile.TemporaryDirectory(prefix="orqevia-recovery-set-") as tmp:
            for rel in sorted(items):
                artifact, digest, counts = items[rel]
                restored = restore_test(artifact, counts, destination=Path(tmp) / rel, expected_sha256=digest)
                result["restored"].append({"relative_source": rel.as_posix(), "status": restored["status"]})
                if restored["status"] != "PASS":
                    result["reason"] = "STORE_RESTORE_FAILED"
                    return result
        result["status"] = "PASS"
        return result
    except (OSError, ValueError, TypeError, KeyError, RecursionError, sqlite3.Error) as exc:
        result["reason"] = "INVALID_RECOVERY_SET"
        result["error_type"] = type(exc).__name__
        return result


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    backup = sub.add_parser("backup", help="back up every *.db under a data directory")
    backup.add_argument("data_dir")
    backup.add_argument("--backup-dir", required=True)
    backup.add_argument("--database", action="append", help="explicit relative .db path; repeat for nested stores")
    backup.add_argument("--verify-restores", action="store_true", help="verify every successful backup in a scratch restore")

    verify = sub.add_parser("verify", help="read-only integrity/foreign-key check")
    verify.add_argument("db_path")

    restore = sub.add_parser("restore-test", help="restore a backup to a scratch file and verify")
    restore.add_argument("backup_path")
    restore.add_argument("--destination", help="retain the restored copy at a new, exclusive path")
    restore.add_argument("--sha256", help="expected SHA-256 from a trusted backup manifest")

    recovery_set = sub.add_parser("restore-set-test", help="verify every explicitly expected snapshot in a disposable workspace")
    recovery_set.add_argument("manifest_path")
    recovery_set.add_argument("--backup-root", required=True)
    recovery_set.add_argument("--sha256", required=True)
    recovery_set.add_argument("--database", action="append", required=True)

    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.command == "backup":
        report = run_backup(args.data_dir, args.backup_dir, inventory=args.database,
                            verify_restores=args.verify_restores)
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0 if report["status"] == "PASS" else 1
    elif args.command == "verify":
        report = integrity_report(args.db_path)
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0 if report["integrity"] == "ok" and report["foreign_key_violations"] == 0 else 1
    elif args.command == "restore-test":
        report = restore_test(args.backup_path, destination=args.destination, expected_sha256=args.sha256)
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0 if report["status"] == "PASS" else 1
    elif args.command == "restore-set-test":
        report = verify_recovery_set(args.manifest_path, args.backup_root,
                                     expected_sha256=args.sha256, inventory=args.database)
        print(json.dumps(report, indent=2, sort_keys=True))
        return 0 if report["status"] == "PASS" else 1
    return 0


if __name__ == "__main__":
    # Direct script execution must resolve the repository's existing strict parser.
    if not __package__:
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    raise SystemExit(main())
