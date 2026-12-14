from decimal import Decimal

import pytest

from app.media_generation import (
    MediaJob,
    MediaJobRequest,
    MediaJobStore,
    MediaProviderError,
)


def request(**changes):
    values = {
        "task_id": "task-media-1",
        "operation": "image",
        "model_path": "official/model/path",
        "payload": {"prompt": "a neutral fixture image"},
        "data_classification": "CLOUD_PERMITTED",
        "max_cost_usd": Decimal("0.10"),
        "charge_authorized": True,
        "idempotency_key": "fixture-idempotency-key",
    }
    values.update(changes)
    return MediaJobRequest.create(**values)


def test_media_request_rejects_unbounded_or_secret_payloads():
    with pytest.raises(MediaProviderError, match="INVALID_MODEL_PATH"):
        request(model_path="../escape")
    with pytest.raises(MediaProviderError, match="MEDIA_PAYLOAD_CONTAINS_SECRET_FIELD"):
        request(payload={"api_key": "must-not-cross-boundary"})
    with pytest.raises(MediaProviderError, match="INVALID_CHARGE_AUTHORIZATION"):
        request(charge_authorized="yes")
    with pytest.raises(MediaProviderError, match="INVALID_MAX_COST_USD"):
        request(max_cost_usd=0)


def test_media_job_store_is_idempotent_and_does_not_store_payload(tmp_path):
    store = MediaJobStore(tmp_path / "media-jobs.db")
    value = request()
    row = store.begin(value, owner_id="owner", provider_id="higgsfield")
    replay = store.begin(value, owner_id="owner", provider_id="higgsfield")
    assert row["idempotency_key"] == replay["idempotency_key"]
    job = MediaJob(
        request_id="d7e6c0f3-6699-4f6c-bb45-2ad7fd9158ff",
        status="queued",
        provider="higgsfield",
        operation="image",
        model_path="official/model/path",
        task_id="task-media-1",
    )
    store.set_submitted(value.idempotency_key, job)
    assert store.active_count(owner_id="owner", provider_id="higgsfield") == 1
    with pytest.raises(MediaProviderError, match="IDEMPOTENCY_CONFLICT"):
        store.begin(request(payload={"prompt": "different"}), owner_id="owner", provider_id="higgsfield")
    with store._connect() as connection:
        columns = {row[1] for row in connection.execute("PRAGMA table_info(media_jobs)")}
    assert "payload" not in columns


def test_media_job_store_owner_scope_and_status_update(tmp_path):
    store = MediaJobStore(tmp_path / "media-jobs.db")
    value = request()
    store.begin(value, owner_id="owner-a", provider_id="higgsfield")
    job = MediaJob(
        request_id="d7e6c0f3-6699-4f6c-bb45-2ad7fd9158ff",
        status="queued",
        provider="higgsfield",
        operation="image",
        model_path="official/model/path",
        task_id="task-media-1",
        estimated_usd=Decimal("0.01"),
    )
    store.set_submitted(value.idempotency_key, job)
    assert store.get(job.request_id, owner_id="owner-a")["status"] == "queued"
    assert store.get(job.request_id, owner_id="owner-b") is None
    completed = MediaJob(
        request_id=job.request_id,
        status="completed",
        provider="higgsfield",
        operation="image",
        model_path="official/model/path",
        task_id="task-media-1",
        outputs=({"type": "image", "url": "https://cdn.example.com/out.png"},),
        estimated_usd=Decimal("0.01"),
    )
    store.update(job.request_id, completed)
    assert store.get(job.request_id, owner_id="owner-a")["status"] == "completed"


def test_uncertain_submission_cannot_acquire_new_execution_provenance(tmp_path):
    store = MediaJobStore(tmp_path / "media.db")
    value = request()
    store.begin(value, owner_id="owner", provider_id="higgsfield")
    with pytest.raises(MediaProviderError, match="SUBMISSION_PROVENANCE_UNCERTAIN"):
        store.begin(value, owner_id="owner", provider_id="higgsfield", reject_pending_replay=True)
    with pytest.raises(MediaProviderError, match="IDEMPOTENCY_CONFLICT"):
        store.begin(value, owner_id="other", provider_id="higgsfield")
    assert store.get_by_idempotency(value.idempotency_key, owner_id="owner")[
        "submission_provenance_json"] is None


@pytest.mark.parametrize("iteration", range(5))
def test_legacy_media_database_migrates_without_relabeling_or_losing_jobs(tmp_path, iteration):
    import sqlite3
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    path = tmp_path / "legacy-media.db"
    value = request()
    # Actual pre-provenance schema, with a completed historical job.
    with sqlite3.connect(path) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS media_jobs (
                idempotency_key TEXT PRIMARY KEY,
                request_sha256 TEXT NOT NULL,
                request_id TEXT UNIQUE,
                task_id TEXT NOT NULL,
                owner_id TEXT NOT NULL,
                provider_id TEXT NOT NULL,
                operation TEXT NOT NULL,
                model_path TEXT NOT NULL,
                status TEXT NOT NULL,
                estimated_usd TEXT,
                correlation_id TEXT,
                error_code TEXT,
                outputs_json TEXT NOT NULL DEFAULT '[]',
                status_url TEXT,
                cancel_url TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        db.execute(
            """INSERT INTO media_jobs (
                idempotency_key, request_sha256, request_id, task_id, owner_id,
                provider_id, operation, model_path, status, estimated_usd,
                outputs_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (value.idempotency_key, "a" * 64, "d7e6c0f3-6699-4f6c-bb45-2ad7fd9158ff",
             value.task_id, "owner", "higgsfield", value.operation, value.model_path,
             "completed", "0.01", '[{"url":"https://example.invalid/output.png"}]',
             "2026-10-19T00:00:00Z", "2026-10-19T00:01:00Z"),
        )
        db.row_factory = sqlite3.Row
        original = dict(db.execute("SELECT * FROM media_jobs").fetchone())

    barrier = Barrier(4, timeout=10)

    def reopen(_):
        barrier.wait()
        return MediaJobStore(path).get_by_idempotency(value.idempotency_key, owner_id="owner")

    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(reopen, range(8)))
    for row in rows:
        assert row == {**original, "submission_provenance_json": None}

    backup = tmp_path / "restored.db"
    with sqlite3.connect(path) as source, sqlite3.connect(backup) as target:
        source.backup(target)
        assert target.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        columns = [row[1] for row in target.execute("PRAGMA table_info(media_jobs)")]
        assert columns.count("submission_provenance_json") == 1
    restored = MediaJobStore(backup)
    assert restored.get_by_idempotency(value.idempotency_key, owner_id="owner") == {
        **original, "submission_provenance_json": None,
    }


@pytest.mark.parametrize("limit,expected", [
    ("concurrent", "MAX_CONCURRENT_JOBS"),
    ("daily", "DAILY_JOB_LIMIT"),
])
def test_media_quota_reserved_atomically_across_store_instances(tmp_path, limit, expected):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    path = tmp_path / "quota.db"
    store = MediaJobStore(path)
    # Initialize schema before starting competing independent connections.
    assert store.active_count(owner_id="owner", provider_id="higgsfield") == 0
    barrier = Barrier(4)
    limits = {"max_concurrent_jobs": 1 if limit == "concurrent" else 10,
              "max_jobs_per_day": 1 if limit == "daily" else 10,
              "since": "2000-01-01T00:00:00+00:00"}

    def admit(i):
        value = request(idempotency_key=f"quota-fixture-{i}")
        barrier.wait(timeout=5)
        try:
            MediaJobStore(path).begin(value, owner_id="owner", provider_id="higgsfield",
                                      reject_pending_replay=True, **limits)
            return "admitted"
        except MediaProviderError as error:
            assert error.pre_execution
            return error.code

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(admit, range(4)))
    assert results.count("admitted") == 1
    assert results.count(expected) == 3
    assert store.active_count(owner_id="owner", provider_id="higgsfield") == 1
    assert store.count_since(owner_id="owner", provider_id="higgsfield",
                             since=limits["since"]) == 1
    assert store.active_count(owner_id="other", provider_id="higgsfield") == 0


@pytest.mark.parametrize("late_status", ["queued", "in_progress", "failed", "canceled", "nsfw"])
def test_delayed_media_status_cannot_overwrite_terminal_result(tmp_path, late_status):
    from dataclasses import replace

    path = tmp_path / "media.db"
    store = MediaJobStore(path)
    value = request()
    store.begin(value, owner_id="owner", provider_id="higgsfield")
    queued = MediaJob(
        request_id="d7e6c0f3-6699-4f6c-bb45-2ad7fd9158ff",
        status="queued",
        provider="higgsfield",
        operation=value.operation,
        model_path=value.model_path,
        task_id=value.task_id,
        estimated_usd=Decimal("0.01"),
    )
    store.set_submitted(value.idempotency_key, queued)
    stale_reader = MediaJobStore(path)
    assert stale_reader.get(queued.request_id, owner_id="owner")["status"] == "queued"
    completed = replace(queued, status="completed",
                        outputs=({"type": "image", "url": "https://cdn.example.com/out.png"},))
    store.update(queued.request_id, completed)
    before = store.get(queued.request_id, owner_id="owner")
    with pytest.raises(MediaProviderError, match="MEDIA_TERMINAL_STATUS_CONFLICT"):
        stale_reader.update(queued.request_id, replace(queued, status=late_status))
    assert store.get(queued.request_id, owner_id="owner") == before
    assert store.active_count(owner_id="owner", provider_id="higgsfield") == 0
    # An exact terminal-state refresh remains allowed.
    stale_reader.update(queued.request_id, completed)
    assert store.get(queued.request_id, owner_id="owner")["status"] == "completed"
