"""PRI-004: local durable review reservations, NOT a publication adapter.

Only a single trusted local process boundary and SQLite filesystem are in scope.
No remote calls, quota consumption, credential handling or deployment authority.
"""

from contextlib import closing, contextmanager
import hashlib
import re
import sqlite3
import uuid

from scripts.portfolio_release_planning import plan

_SCHEMA = """
CREATE TABLE IF NOT EXISTS release_review (
    reservation_id TEXT PRIMARY KEY,
    repository TEXT NOT NULL,
    source_sha TEXT NOT NULL,
    artifact_sha256 TEXT NOT NULL,
    receipt_sha256 TEXT NOT NULL,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('ACTIVE','CLOSED')),
    closed_at TEXT,
    resolution_sha256 TEXT,
    UNIQUE(repository, artifact_sha256)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_review
ON release_review(status) WHERE status = 'ACTIVE';
"""
_DIGEST = re.compile(r"[0-9a-f]{64}")


def initialize(path):
    """Initialize only the dedicated local review database."""
    with closing(sqlite3.connect(path, timeout=5)) as db:
        db.execute("PRAGMA synchronous=FULL")
        db.executescript(_SCHEMA)
        db.commit()


@contextmanager
def _transaction(path):
    # mode=rw avoids silently creating a replacement database on a typo.
    from pathlib import Path

    uri = Path(path).resolve().as_uri() + "?mode=rw"
    with closing(sqlite3.connect(uri, uri=True, timeout=5)) as db:
        db.execute("PRAGMA synchronous=FULL")
        db.execute("BEGIN IMMEDIATE")
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise


def _result(decision, reservation_id=None):
    return {
        "decision": decision,
        "reservation_id": reservation_id,
        "publication_authorized": False,
        "quota_reserved": False,
    }


def reserve(path, inventory, observed, candidates, *, now, max_age=900, required_checks_by_repository=None):
    """Re-evaluate inputs and atomically reserve at most one review slot.

    Normalized evidence is not authenticated here. A reservation is merely
    a local review record; it must never be accepted as a publication token.
    An uncertain active reservation never expires automatically.
    """
    with _transaction(path) as db:
        active = db.execute("SELECT reservation_id FROM release_review WHERE status='ACTIVE'").fetchone()
        if active is not None:
            return _result("HOLD_ACTIVE_REVIEW")
        # Remove previously reviewed artifacts from selection only after
        # evaluating the original batch (including conflicting observations).
        proposal = plan(inventory, observed, candidates, now=now, max_age=max_age,
                        required_checks_by_repository=required_checks_by_repository)
        first = proposal["review_candidate"]
        if first is None:
            return _result("HOLD_OR_NO_CHANGE")
        for row in [first, *proposal["deferred"]]:
            previous = db.execute(
                "SELECT reservation_id FROM release_review WHERE repository=? AND artifact_sha256=?",
                (row["repository"], row["artifact_sha256"]),
            ).fetchone()
            if previous is not None:
                continue
            identifier = uuid.uuid4().hex
            db.execute(
                "INSERT INTO release_review "
                "(reservation_id,repository,source_sha,artifact_sha256,"
                "receipt_sha256,created_at,status) VALUES (?,?,?,?,?,?,'ACTIVE')",
                (
                    identifier,
                    row["repository"],
                    row["source_sha"],
                    row["artifact_sha256"],
                    row["receipt_sha256"],
                    row["evaluated_at"],
                ),
            )
            return _result("REVIEW_RESERVED", identifier)
        return _result("HOLD_PREVIOUSLY_REVIEWED_ARTIFACT")


def close_review(path, reservation_id, *, resolution_sha256, now):
    """Close a review after explicit local reconciliation.

    Caller identity and resolution provenance are outside this reference.
    Closed artifacts remain deduplicated; no automatic retry or release.
    """
    if (
        not isinstance(reservation_id, str)
        or re.fullmatch(r"[0-9a-f]{32}", reservation_id) is None
        or not isinstance(resolution_sha256, str)
        or _DIGEST.fullmatch(resolution_sha256) is None
        or now.tzinfo is None
        or now.utcoffset() is None
    ):
        raise ValueError("exact reservation, resolution digest and aware clock required")
    with _transaction(path) as db:
        cursor = db.execute(
            "UPDATE release_review SET status='CLOSED',closed_at=?,"
            "resolution_sha256=? WHERE reservation_id=? AND status='ACTIVE'",
            (now.isoformat(), resolution_sha256, reservation_id),
        )
        if cursor.rowcount != 1:
            return _result("HOLD_UNKNOWN_OR_CLOSED_REVIEW")
        return _result("REVIEW_CLOSED", reservation_id)


def snapshot(path):
    """Return local review metadata, never secrets or authorization."""
    with _transaction(path) as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute("SELECT * FROM release_review ORDER BY created_at,reservation_id")]


def resolution_digest(data):
    """Hash caller-supplied local reconciliation bytes; not a signature."""
    if not isinstance(data, bytes) or not 0 < len(data) <= 65536:
        raise ValueError("bounded reconciliation bytes required")
    return hashlib.sha256(data).hexdigest()
