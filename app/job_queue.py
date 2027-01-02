"""Governed, persistent shared compute queue for all ORQEVIA agents."""
from __future__ import annotations

import json
import hashlib
import re
import math
import os
import sqlite3
import threading
import time
import uuid
from asyncio import CancelledError
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from dataclasses import asdict, dataclass
from decimal import Decimal, InvalidOperation
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from .agent_registry import RegistryError, canonical_agent_id
from .observability import record_counter, record_duration, span, traced
from .provider_runtime import bounded_env_int, bounded_env_float, finite_real


TERMINAL = {"completed", "failed", "cancelled", "budget_blocked"}
# Batch manifests are bounded inputs to the existing queue, not a second backlog.
MAX_BATCH_MEMBERS = 100
MAX_BATCH_BYTES = 2_000_000
BATCH_JOB_FIELDS = (
    'agent', 'prompt', 'priority', 'model_role', 'model', 'ram_mb', 'vram_mb',
    'timeout_seconds', 'max_retries', 'max_cost_usd', 'allow_cloud',
    'external_execution', 'preferred_provider', 'data_classification',
    'task_class', 'response_format', 'response_schema', 'response_schema_order',
)


PRIORITIES = {"background": 10, "low": 25, "normal": 50, "high": 75, "critical": 100}


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class QueuePolicy:
    # Production remains at one inference slot. Candidate N>1 needs a measured
    # profile and bounded Owner reserve before monitored acceptance.
    global_concurrency: int = 1
    per_agent_concurrency: int = 1
    # Zero disables reservation. A positive value caps simultaneous local
    # noncritical inference and leaves capacity for an arriving Owner request.
    background_concurrency: int = 0
    local_ram_mb: int = 32768
    local_vram_mb: int = 0
    cloud_wait_seconds: int = 300
    starvation_interval_seconds: int = 300
    starvation_boost_per_interval: int = 10
    starvation_boost_cap: int = 100
    max_job_cost_usd: float = 2.0
    daily_cost_ceiling_usd: float = 10.0
    # A separate upper bound also covers inline governed cloud requests. It
    # never increases the measured global/local worker limit.
    cloud_concurrency: int = 1
    coordinated: bool = False
    max_waiting_jobs: int = 64

    @classmethod
    def from_env(cls) -> "QueuePolicy":
        return cls(
            global_concurrency=bounded_env_int("ORQEVIA_QUEUE_CONCURRENCY", 1, 1, 29),
            per_agent_concurrency=bounded_env_int("ORQEVIA_AGENT_CONCURRENCY", 1, 1, 8),
            background_concurrency=bounded_env_int("ORQEVIA_BACKGROUND_INFERENCE_LIMIT", 0, 0, 29),
            local_ram_mb=bounded_env_int("ORQEVIA_LOCAL_RAM_MB", 32768, 1024, 1048576),
            local_vram_mb=bounded_env_int("ORQEVIA_LOCAL_VRAM_MB", 0, 0, 1048576),
            cloud_wait_seconds=bounded_env_int("ORQEVIA_CLOUD_WAIT_SECONDS", 300, 0, 86400),
            starvation_interval_seconds=bounded_env_int("ORQEVIA_STARVATION_INTERVAL_SECONDS", 300, 1, 86400),
            starvation_boost_per_interval=bounded_env_int("ORQEVIA_STARVATION_BOOST", 10, 1, 100),
            starvation_boost_cap=bounded_env_int("ORQEVIA_STARVATION_BOOST_CAP", 100, 1, 1000),
            max_job_cost_usd=bounded_env_float("ORQEVIA_MAX_JOB_COST_USD", 2.0, 0, 10000, invalid=0),
            daily_cost_ceiling_usd=bounded_env_float("ORQEVIA_DAILY_COST_USD", 10.0, 0, 100000, invalid=0),
            cloud_concurrency=bounded_env_int("ORQEVIA_CLOUD_REQUEST_CAPACITY", 1, 1, 4),
            coordinated=os.getenv('ORQEVIA_OUTPUT_QUEUE_MODE') == 'home_eco',
            max_waiting_jobs=bounded_env_int('ORQEVIA_MAX_WAITING_JOBS', 64, 1, 4096),
        )


@dataclass(frozen=True)
class Provider:
    name: str
    kind: str  # local | cloud
    model: str
    ram_mb: int
    vram_mb: int
    concurrency: int
    input_cost_per_mtok: float = 0.0
    output_cost_per_mtok: float = 0.0
    max_output_tokens: int = 4096
    explicit_selection_required: bool = False
    # Trusted fixed-price request contracts, never a client-supplied rate.
    maximum_charge_usd: str | None = None


class JobQueue:
    """SQLite queue with atomic leases and resource/cost admission control."""

    def __init__(self, db_path: str | Path, policy: QueuePolicy | None = None, *, guardian=None):
        self.db_path = str(db_path)
        self.policy = policy or QueuePolicy.from_env()
        self.backend_endpoint = os.getenv('OLLAMA_BASE_URL', 'http://ollama:11434').rstrip('/')
        from .resource_guardian import ResourceGuardian
        self.guardian = guardian if guardian is not None else ResourceGuardian.from_environment()
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.wake = threading.Event()
        self._init()
        if self.guardian is not None:
            with self.connect() as connection:
                self.guardian.install(connection)

    @contextmanager
    def connect(self, *, create: bool = False, read_only: bool = False, busy_timeout_ms: int = 15000) -> Iterator[sqlite3.Connection]:
        """Open an existing queue; only explicit initialization may create it."""
        if create and read_only:
            raise ValueError("Cannot create a read-only queue")
        mode = "ro" if read_only else "rwc" if create else "rw"
        c = sqlite3.connect(Path(self.db_path).resolve().as_uri() + "?mode=" + mode,
                            uri=True, timeout=20, check_same_thread=False)
        try:
            c.row_factory = sqlite3.Row
            c.execute(f"PRAGMA busy_timeout={int(busy_timeout_ms)}")
            if read_only:
                c.execute("PRAGMA query_only=ON")
            with c:
                yield c
        finally:
            c.close()

    def _init(self) -> None:
        with self.connect(create=True) as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript("""
            CREATE TABLE IF NOT EXISTS compute_jobs(
              id TEXT PRIMARY KEY, agent TEXT NOT NULL, prompt TEXT NOT NULL,
              priority INTEGER NOT NULL, model_role TEXT NOT NULL, model TEXT,
              ram_mb INTEGER NOT NULL, vram_mb INTEGER NOT NULL,
              timeout_seconds INTEGER NOT NULL, max_retries INTEGER NOT NULL,
              attempts INTEGER NOT NULL DEFAULT 0, max_cost_usd REAL NOT NULL,
              allow_cloud INTEGER NOT NULL DEFAULT 0, external_execution INTEGER NOT NULL DEFAULT 0,
              status TEXT NOT NULL, approval_status TEXT NOT NULL, approval_reason TEXT,
              provider TEXT, route_reason TEXT, lease_until REAL, estimated_cost_usd REAL DEFAULT 0,
              actual_cost_usd REAL DEFAULT 0, input_tokens INTEGER DEFAULT 0, output_tokens INTEGER DEFAULT 0,
              result TEXT, error TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
              started_at TEXT, completed_at TEXT);
            CREATE INDEX IF NOT EXISTS idx_compute_claim ON compute_jobs(status,priority DESC,created_at);
            CREATE INDEX IF NOT EXISTS idx_compute_agent ON compute_jobs(agent,status);
            CREATE TABLE IF NOT EXISTS compute_approvals(
              id TEXT PRIMARY KEY, job_id TEXT NOT NULL, decision TEXT NOT NULL,
              actor TEXT NOT NULL, reason TEXT, created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS compute_events(
              id TEXT PRIMARY KEY, job_id TEXT, event_type TEXT NOT NULL,
              details_json TEXT NOT NULL, created_at TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS idx_compute_request_evidence
              ON compute_events(job_id,event_type) WHERE event_type IN
                ('local_request_dispatched','local_request_completed');
            CREATE INDEX IF NOT EXISTS idx_compute_pre_dispatch
              ON compute_events(job_id) WHERE event_type='local_dispatch_protocol_entered';
            CREATE TABLE IF NOT EXISTS compute_submission_keys(
              agent TEXT NOT NULL, key_sha256 TEXT NOT NULL, request_sha256 TEXT NOT NULL,
              job_id TEXT NOT NULL, PRIMARY KEY(agent,key_sha256));
            CREATE INDEX IF NOT EXISTS compute_submission_job_idx ON compute_submission_keys(job_id);
            CREATE TABLE IF NOT EXISTS compute_cancelled_submissions(
              agent TEXT NOT NULL, key_sha256 TEXT NOT NULL, request_sha256 TEXT NOT NULL,
              cancelled_at TEXT NOT NULL, PRIMARY KEY(agent,key_sha256));
            CREATE TABLE IF NOT EXISTS compute_batches(
              id TEXT PRIMARY KEY, key_sha256 TEXT NOT NULL UNIQUE,
              request_sha256 TEXT NOT NULL, member_count INTEGER NOT NULL,
              created_at TEXT NOT NULL, cancelled_at TEXT);
            CREATE INDEX IF NOT EXISTS idx_compute_batches_created
              ON compute_batches(created_at DESC,id DESC);
            CREATE TABLE IF NOT EXISTS compute_batch_jobs(
              batch_id TEXT NOT NULL REFERENCES compute_batches(id),
              member_index INTEGER NOT NULL, generation INTEGER NOT NULL,
              job_id TEXT NOT NULL UNIQUE REFERENCES compute_jobs(id),
              PRIMARY KEY(batch_id,member_index,generation));
            CREATE TABLE IF NOT EXISTS backend_worker_heartbeat(
              id INTEGER PRIMARY KEY CHECK(id=1), source_revision TEXT NOT NULL,
              last_tick_epoch REAL NOT NULL, tick_sequence INTEGER NOT NULL,
              state TEXT NOT NULL);
            """)
            from .background_admission import AGENT_ADMISSION_SCHEMA
            c.executescript(AGENT_ADMISSION_SCHEMA)
            # executescript commits implicitly; keep the column upgrades in one
            # SQLite write transaction.
            c.execute("BEGIN IMMEDIATE")

            # The schema snapshot is protected by the same write transaction.
            columns={r[1] for r in c.execute('PRAGMA table_info(compute_jobs)')}
            if 'classification' not in columns:
                c.execute("ALTER TABLE compute_jobs ADD COLUMN classification TEXT DEFAULT 'R0'")
                columns.add('classification')
            if 'harness_envelope' not in columns:
                c.execute('ALTER TABLE compute_jobs ADD COLUMN harness_envelope TEXT')
                columns.add('harness_envelope')
            for name,definition in [('preferred_provider','TEXT'),('data_classification',"TEXT DEFAULT 'LOCAL_ONLY'"),('task_class',"TEXT DEFAULT 'auto'"),('response_format',"TEXT DEFAULT 'text'"),('response_schema','TEXT'),('response_schema_order',"TEXT DEFAULT 'canonical'"),('inference_receipt','TEXT')]:
                if name not in columns:c.execute(f'ALTER TABLE compute_jobs ADD COLUMN {name} {definition}')
            if 'cloud_inflight' not in columns:
                c.execute('ALTER TABLE compute_jobs ADD COLUMN cloud_inflight INTEGER NOT NULL DEFAULT 0')
                # Legacy rows have no reliable dispatch-kind evidence. NULL
                # identities or a cloud provider named like a local one cannot
                # prove cleanup; conservatively retain all cloud-eligible work.
                c.execute("UPDATE compute_jobs SET cloud_inflight=1 WHERE status='running' AND allow_cloud=1")
            for name, definition in [('lifecycle_state', 'TEXT'), ('timings_json', 'TEXT'),
                                     ('local_inflight', 'INTEGER NOT NULL DEFAULT 0'),
                                     ('not_before', 'REAL NOT NULL DEFAULT 0')]:
                if name not in columns:
                    c.execute(f'ALTER TABLE compute_jobs ADD COLUMN {name} {definition}')
            # Sparse, derived index over existing ownership state. Build only
            # after legacy columns exist; settled history needs no index entry.
            c.execute("""CREATE INDEX IF NOT EXISTS idx_compute_occupancy
                ON compute_jobs(local_inflight,cloud_inflight,status)
                WHERE status='running' OR cloud_inflight=1 OR local_inflight=1""")

    def _event(self, c: sqlite3.Connection, job_id: str | None, event: str, details: dict) -> None:
        c.execute("INSERT INTO compute_events VALUES(?,?,?,?,?)",
                  (str(uuid.uuid4()), job_id, event, json.dumps(details, separators=(",", ":")), utcnow()))

    @staticmethod
    def _validate_local_request_binding(receipt, expected_attempt):
        if (type(expected_attempt) is not int or expected_attempt < 1
                or not isinstance(receipt, dict)
                or set(receipt) not in (
                    {'route', 'request_payload_sha256'},
                    {'route', 'request_payload_sha256', 'request_wire_sha256'},
                )
                or receipt['route'] not in ('/api/chat', '/api/embeddings')
                or not isinstance(receipt['request_payload_sha256'], str)
                or not re.fullmatch(r'[0-9a-f]{64}', receipt['request_payload_sha256'])
                or ('request_wire_sha256' in receipt and (
                    not isinstance(receipt['request_wire_sha256'], str)
                    or not re.fullmatch(r'[0-9a-f]{64}', receipt['request_wire_sha256'])
                ))):
            raise ValueError("invalid local request evidence")

    def _local_request_evidence(self, c, job_id, attempt, event):
        prior = c.execute("""SELECT details_json FROM compute_events
            WHERE job_id=? AND event_type=? AND event_type IN
                ('local_request_dispatched','local_request_completed')
            AND json_extract(details_json,'$.attempt')=?
            LIMIT 1""", (job_id, event, attempt)).fetchone()
        return json.loads(prior[0]) if prior else None

    def _local_request_state(self, c, row):
        """Classify only this attempt's durable wire evidence, never model residency."""
        if not row['local_inflight']:
            return 'UNTRACKED'
        dispatched = self._local_request_evidence(c, row['id'], row['attempts'], 'local_request_dispatched')
        completed = self._local_request_evidence(c, row['id'], row['attempts'], 'local_request_completed')
        if dispatched is None:
            if completed is not None:
                return 'UNCERTAIN'
            marker = c.execute("""SELECT details_json FROM compute_events
                WHERE job_id=? AND event_type='local_dispatch_protocol_entered'
                AND json_extract(details_json,'$.attempt')=? LIMIT 1""",
                (row['id'],row['attempts'])).fetchone()
            if marker and json.loads(marker[0]) == {'attempt':row['attempts'],'provider':row['provider']}:
                return 'PRE_DISPATCH'
            return 'UNTRACKED'
        if not isinstance(dispatched, dict) or not isinstance(completed, dict):
            return 'UNCERTAIN'
        binding = {key: dispatched.get(key) for key in ('route','request_payload_sha256')}
        if 'request_wire_sha256' in dispatched:
            binding['request_wire_sha256'] = dispatched['request_wire_sha256']
        try:
            self._validate_local_request_binding(binding, row['attempts'])
        except ValueError:
            return 'UNCERTAIN'
        if (dispatched == {**binding, 'attempt': row['attempts'], 'provider': row['provider']}
                and completed == {**binding, 'attempt': row['attempts'],
                                  'scope': 'REQUEST_RESPONSE_OBSERVED', 'backend_wide_quiescence': False}):
            return 'RESPONSE_OBSERVED'
        return 'UNCERTAIN'

    def _uncertain_local_request(self, c, row):
        return self._local_request_state(c, row) == 'UNCERTAIN'

    def _hold_uncertain_local(self, c, row):
        """Keep uncertain physical ownership distinct from retryable work."""
        if row['lifecycle_state'] == 'SETTLEMENT_REQUIRED' and row['status'] in TERMINAL:
            return
        ts = utcnow()
        c.execute("""UPDATE compute_jobs SET
            status=CASE WHEN status IN ('running','queued') THEN 'failed' ELSE status END,
            error=CASE WHEN status IN ('running','queued') THEN 'LOCAL_BACKEND_SETTLEMENT_REQUIRED' ELSE error END,
            lifecycle_state='SETTLEMENT_REQUIRED',lease_until=NULL,
            completed_at=COALESCE(completed_at,?),updated_at=? WHERE id=?""", (ts,ts,row['id']))
        self._event(c, row['id'], 'local_backend_settlement_required', {'attempt': row['attempts']})

    def enter_local_dispatch_protocol(self, job_id, provider, *, expected_attempt):
        """Mark a trusted executor whose only wire path requires the dispatch fence."""
        if type(expected_attempt) is not int or expected_attempt < 1:
            raise ValueError("exact execution attempt required")
        with self.lock, self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT * FROM compute_jobs WHERE id=?", (job_id,)).fetchone()
            if (not row or row['status'] != 'running' or row['attempts'] != expected_attempt
                    or row['provider'] != provider or not row['local_inflight'] or row['cloud_inflight']):
                return False
            if self._local_request_state(c, row) != 'UNTRACKED':
                return False
            self._event(c,job_id,'local_dispatch_protocol_entered',{'attempt':expected_attempt,'provider':provider})
            return True

    @staticmethod
    def _single_flight_deadline_valid(deadline):
        return (type(deadline) in (int, float) and math.isfinite(deadline)
                and deadline > time.time())

    @staticmethod
    def _single_flight_table_present(c):
        return bool(c.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='compute_single_flights'"
        ).fetchone())

    def _single_flight_source_fresh(self, c, job_id):
        # Called within an existing claim or dispatch transaction.
        row = c.execute(
            "SELECT expires_epoch,state FROM compute_single_flights WHERE source_job_id=?",
            (job_id,),
        ).fetchone()
        return row is None or (row["state"] == "ACTIVE"
                               and self._single_flight_deadline_valid(row["expires_epoch"]))

    def record_local_request_dispatch(self, job_id, provider, receipt, *, expected_attempt):
        """Commit an exclusive dispatch intent before any backend network request."""
        self._validate_local_request_binding(receipt, expected_attempt)
        with self.lock, self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            self._require_current_guardian(c)
            row = c.execute("SELECT attempts,status,provider,cloud_inflight,lease_until,priority,local_inflight FROM compute_jobs WHERE id=?", (job_id,)).fetchone()
            if (row is None or row['attempts'] != expected_attempt or row['provider'] != provider
                    or row['cloud_inflight'] or row['status'] != 'running'
                    or row['lease_until'] is None or row['lease_until'] <= time.time()):
                return False
            if self.guardian is not None:
                from .resource_guardian import background_paused
                if not row['local_inflight'] or (row['priority'] < PRIORITIES['normal'] and background_paused(c)):
                    return False
            if self._local_request_evidence(c, job_id, expected_attempt, 'local_request_dispatched') is not None:
                return False
            # Single-flight is a qualification-only contract until the actual
            # model identity and effective payload are bound by trusted runtime
            # evidence. A fresh reservation alone is not wire authorization.
            if self._single_flight_table_present(c) and c.execute(
                "SELECT 1 FROM compute_single_flights WHERE source_job_id=?",
                (job_id,),
            ).fetchone():
                return False
            self._event(c, job_id, 'local_request_dispatched', {**receipt, 'attempt': expected_attempt, 'provider': provider})
            return True

    def record_local_request_completion(self, job_id: str, provider: str, receipt: dict, *, expected_attempt: int) -> bool:
        """Record request-level response evidence; never release ownership here."""
        self._validate_local_request_binding(receipt, expected_attempt)
        details = {**receipt, 'attempt': expected_attempt,
                   'scope': 'REQUEST_RESPONSE_OBSERVED', 'backend_wide_quiescence': False}
        try:
            with self.lock, self.connect() as c:
                c.execute("BEGIN IMMEDIATE")
                row = c.execute("SELECT attempts,status,provider,local_inflight,cloud_inflight FROM compute_jobs WHERE id=?", (job_id,)).fetchone()
                if (row is None or row['attempts'] != expected_attempt or row['provider'] != provider
                        or row['cloud_inflight'] or (row['status'] != 'running' and not row['local_inflight'])):
                    return False
                dispatch = self._local_request_evidence(c, job_id, expected_attempt, 'local_request_dispatched')
                if dispatch is None or dispatch != {**receipt, 'attempt': expected_attempt, 'provider': provider}:
                    return False
                prior = self._local_request_evidence(c, job_id, expected_attempt, 'local_request_completed')
                if prior:
                    return prior == details
                self._event(c, job_id, 'local_request_completed', details)
                return True
        except (OSError, sqlite3.Error):
            record_counter('orqevia.queue.completion_evidence_failures', 1, {'component':'compute-queue'})
            return False

    def record_execution_failure(self, job_id: str, error: BaseException, provider_kind: str, *, expected_attempt: int | None = None) -> None:
        """Record value-free provenance before terminal mapping changes the stage."""
        from .execution_diagnostics import failure_details
        try:
            with self.lock, self.connect() as c:
                c.execute('BEGIN IMMEDIATE')
                row = c.execute('SELECT lifecycle_state,status,attempts FROM compute_jobs WHERE id=?', (job_id,)).fetchone()
                if row is None or (expected_attempt is not None and row['attempts'] != expected_attempt):
                    return
                details = failure_details(error, stage=row['lifecycle_state'] or 'EXECUTING',
                                          provider_kind=provider_kind)
                self._event(c, job_id, 'execution_failure', details)
        except Exception:
            # A diagnostic outage must not replace the actual task outcome.
            record_counter('orqevia.execution.diagnostic_failures', 1, {'component':'compute-queue'})

    def submit(self, *, agent: str, prompt: str, priority: str | int = "normal",
               model_role: str = "auto", model: str = "", ram_mb: int = 1024,
               vram_mb: int = 0, timeout_seconds: int = 300, max_retries: int = 2,
               max_cost_usd: float = 0.0, allow_cloud: bool = False,
               external_execution: bool = False, harness_envelope: dict | None = None, classification: str = "R0", preferred_provider: str | None = None, data_classification: str = 'LOCAL_ONLY', task_class: str = 'auto', response_format: str = 'text', response_schema: dict | None = None, response_schema_order: str = 'canonical', idempotency_key: str | None = None, request_digest: str | None = None, reservation_seconds: int = 0, before_admission=None, _single_flight_id: str | None = None) -> dict:
        return self._submit(**{key: value for key, value in locals().items() if key != 'self'})

    def _submit(self, *, agent: str, prompt: str, priority: str | int = "normal",
               model_role: str = "auto", model: str = "", ram_mb: int = 1024,
               vram_mb: int = 0, timeout_seconds: int = 300, max_retries: int = 2,
               max_cost_usd: float = 0.0, allow_cloud: bool = False,
               external_execution: bool = False, harness_envelope: dict | None = None, classification: str = "R0", preferred_provider: str | None = None, data_classification: str = 'LOCAL_ONLY', task_class: str = 'auto', response_format: str = 'text', response_schema: dict | None = None, response_schema_order: str = 'canonical', idempotency_key: str | None = None, request_digest: str | None = None, reservation_seconds: int = 0, before_admission=None, _single_flight_id: str | None = None, _connection: sqlite3.Connection | None = None) -> dict:
        # The generated internal namespace is not an ordinary submission key.
        if (_single_flight_id is None and isinstance(idempotency_key, str)
                and re.fullmatch(r"sf-[0-9a-f]{32}", idempotency_key)):
            raise ValueError("Single-flight submission keys are reserved")
        # Internal single-flight admission uses this same transaction, never a
        # caller-provided digest, external callback or held-job bypass.
        if _single_flight_id is not None and (
            not isinstance(_single_flight_id, str)
            or not re.fullmatch(r"[0-9a-f]{32}", _single_flight_id)
            or idempotency_key != "sf-" + _single_flight_id
            or request_digest is not None or before_admission is not None
            or reservation_seconds != 0 or allow_cloud is not False
            or external_execution is not False
        ):
            raise ValueError("Invalid internal single-flight binding")
        if not finite_real(max_cost_usd) or max_cost_usd < 0:
            raise ValueError("Invalid maximum job cost")
        # Bind the complete submitted request before local normalization. Reusing
        # a key with a changed request must never disclose or dispatch a new job.
        if idempotency_key is not None:
            if not isinstance(idempotency_key,str) or not re.fullmatch(r'[A-Za-z0-9._:-]{1,128}',idempotency_key):
                raise ValueError('invalid idempotency_key')
            submitted={key:value for key,value in locals().items() if key not in {'self','idempotency_key','request_digest','before_admission','_single_flight_id','_connection'}
                       and not (key == 'response_schema' and value is None)
                       and not (key == 'response_schema_order' and value == 'canonical')
                       and not (key == 'reservation_seconds' and value == 0)}
            request_hash=(request_digest if isinstance(request_digest,str) and re.fullmatch('[0-9a-f]{64}',request_digest)
                          else hashlib.sha256(json.dumps(submitted,sort_keys=True,allow_nan=False,separators=(',',':')).encode()).hexdigest())
            key_hash=hashlib.sha256(idempotency_key.encode()).hexdigest()
        if not agent.strip() or not prompt.strip(): raise ValueError("agent and prompt are required")
        if type(reservation_seconds) is not int or not 0 <= reservation_seconds <= 3600:
            raise ValueError('Reservation must be bounded to 0..3600 seconds')
        if response_format not in {'text', 'strict_json'}: raise ValueError('invalid response_format')
        if type(response_schema_order) is not str or response_schema_order not in {'canonical', 'declared'}:
            raise ValueError('invalid response_schema_order')
        if response_schema is None and response_schema_order != 'canonical':
            raise ValueError('Declared schema order requires a response schema')
        if response_schema is not None:
            from .response_schema import canonicalize_schema, validated_wire_schema
            if response_format != 'strict_json' or allow_cloud or external_execution:
                raise ValueError('Response schema requires local strict_json execution')
            response_schema = (validated_wire_schema(response_schema) if response_schema_order == 'declared'
                               else canonicalize_schema(response_schema))
        try:
            canonical_agent = canonical_agent_id(agent)
        except RegistryError as exc:
            raise ValueError(str(exc)) from exc
        p = PRIORITIES.get(priority, 50) if isinstance(priority, str) else max(0, min(100, int(priority)))
        role = model_role.lower()
        if role not in {"auto", "fast", "deep", "embedding", "evaluator"}: raise ValueError("invalid model_role")
        job_cap = min(max(0.0, float(max_cost_usd)), self.policy.max_job_cost_usd)
        status = "held" if reservation_seconds else "queued"
        approval = "not_required"  # retained database column; never a prerequisite
        if before_admission is not None:
            if (not callable(before_admission) or idempotency_key is None
                    or request_digest is not None):
                raise ValueError('invalid admission intent callback')
            # Persist the exact queue-computed digest before the job transaction.
            # Failure here leaves no new queue job or submission binding.
            before_admission(canonical_agent, idempotency_key, request_hash)
        jid, ts = str(uuid.uuid4()), utcnow()
        with self.lock, (self.connect() if _connection is None else nullcontext(_connection)) as c:
            if _connection is not None and not c.in_transaction:
                raise ValueError('Batch admission requires an active transaction')
            if self.policy.coordinated and not c.in_transaction:
                c.execute('BEGIN IMMEDIATE')
            if idempotency_key is not None:
                # Serialize competing submissions across independent processes,
                # before reading the key. The binding and job commit atomically.
                if not c.in_transaction:
                    c.execute('BEGIN IMMEDIATE')
                prior=c.execute('SELECT request_sha256,job_id FROM compute_submission_keys WHERE agent=? AND key_sha256=?',(canonical_agent,key_hash)).fetchone()
                if _single_flight_id is not None:
                    flight = c.execute(
                        "SELECT state,source_job_id,request_json,expires_epoch,fingerprint,expected_contract_json "
                        "FROM compute_single_flights WHERE id=?",
                        (_single_flight_id,),
                    ).fetchone()
                    if prior:
                        if (not flight or flight["state"] != "ACTIVE"
                                or flight["source_job_id"] != prior["job_id"]):
                            raise ValueError("SINGLE_FLIGHT_SOURCE_BINDING_CONFLICT")
                    else:
                        if (not flight or flight["state"] != "PENDING" or flight["source_job_id"]
                                or not c.execute(
                                    "SELECT 1 FROM compute_flight_consumers WHERE flight_id=? AND cancelled=0 LIMIT 1",
                                    (_single_flight_id,),
                                ).fetchone()):
                            raise ValueError("SINGLE_FLIGHT_NOT_PENDING")
                        if not self._single_flight_deadline_valid(flight["expires_epoch"]):
                            raise ValueError("SINGLE_FLIGHT_EXPIRED")
                        # The persisted request must match the exact admitted input.
                        from inspect import signature

                        try:
                            pending = json.loads(flight["request_json"])
                        except (TypeError, ValueError, RecursionError) as exc:
                            raise ValueError("SINGLE_FLIGHT_REQUEST_CONFLICT") from exc
                        if not isinstance(pending, dict) or any(
                            key in pending for key in (
                                "self", "idempotency_key", "request_digest", "before_admission",
                                "_single_flight_id", "reservation_seconds",
                            )
                        ):
                            raise ValueError("SINGLE_FLIGHT_REQUEST_CONFLICT")
                        # A changed pending payload must not inherit the original
                        # reservation's expected request identity. Legacy pending
                        # rows lack that evidence and must not be reconstructed.
                        from .single_flight import pending_contract_matches

                        if not pending_contract_matches(
                            pending, flight["expected_contract_json"], flight["fingerprint"]
                        ):
                            raise ValueError("SINGLE_FLIGHT_REQUEST_CONTRACT_CONFLICT")
                        # Bind omitted fields to the queue's actual defaults.
                        # Subset matching would allow a caller to inject a
                        # different priority, cost cap or other omitted option.
                        try:
                            expected = signature(JobQueue.submit).bind(self, **pending)
                            expected.apply_defaults()
                            actual = dict(submitted)
                            actual.setdefault("response_schema", None)
                            actual.setdefault("response_schema_order", "canonical")
                            actual.setdefault("reservation_seconds", 0)
                            expected_args = {
                                k: v for k, v in expected.arguments.items()
                                if k not in {"self", "idempotency_key", "request_digest", "before_admission", "_single_flight_id"}
                            }
                            matches = (
                                json.dumps(expected_args, sort_keys=True, allow_nan=False, separators=(",", ":"))
                                == json.dumps(actual, sort_keys=True, allow_nan=False, separators=(",", ":"))
                            )
                        except (TypeError, ValueError):
                            matches = False
                        if not matches:
                            raise ValueError("SINGLE_FLIGHT_REQUEST_CONFLICT")
                if prior:
                    if prior['request_sha256']!=request_hash:raise ValueError('idempotency_key conflicts with an existing request')
                    return dict(c.execute('SELECT * FROM compute_jobs WHERE id=?',(prior['job_id'],)).fetchone())
                cancelled=c.execute('SELECT request_sha256 FROM compute_cancelled_submissions WHERE agent=? AND key_sha256=?',(canonical_agent,key_hash)).fetchone()
                if cancelled:
                    if cancelled['request_sha256']!=request_hash:
                        raise ValueError('idempotency_key conflicts with a cancelled request')
                    raise ValueError('SUBMISSION_CANCELLED')
            if self.policy.coordinated and c.execute("SELECT count(*) FROM compute_jobs WHERE status='queued'").fetchone()[0] >= self.policy.max_waiting_jobs:
                raise ValueError('INFERENCE_QUEUE_FULL')
            c.execute("""INSERT INTO compute_jobs
              (id,agent,prompt,priority,model_role,model,ram_mb,vram_mb,timeout_seconds,max_retries,
               max_cost_usd,allow_cloud,external_execution,status,approval_status,created_at,updated_at)
              VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
              (jid,canonical_agent,prompt,p,role,model.strip(),max(0,int(ram_mb)),max(0,int(vram_mb)),
               max(1,min(86400,int(timeout_seconds))),max(0,min(10,int(max_retries))),job_cap,
               int(allow_cloud),int(external_execution),status,approval,ts,ts))
            self._event(c,jid,"submitted",{"status":status,"priority":p,"approval":approval,"agent":canonical_agent})
            if reservation_seconds:
                # Internal callers reserve in the INSERT transaction, so another
                # process cannot execute a benchmark before its owner claims it.
                c.execute('UPDATE compute_jobs SET lease_until=? WHERE id=?',
                          (time.time() + reservation_seconds, jid))
            if self.policy.coordinated:
                c.execute("UPDATE compute_jobs SET lifecycle_state='QUEUED',timings_json=? WHERE id=?",
                          (json.dumps({'created_at': time.time(), 'queued_at': time.time()}), jid))
                for phase in ('CREATED', 'VALIDATED', 'QUEUED'):
                    self._event(c, jid, 'lifecycle', {'phase': phase})
            c.execute('UPDATE compute_jobs SET classification=? WHERE id=?',(classification,jid))
            c.execute('UPDATE compute_jobs SET preferred_provider=?,data_classification=?,task_class=? WHERE id=?',(preferred_provider,data_classification,task_class,jid))
            c.execute('UPDATE compute_jobs SET response_format=? WHERE id=?',(response_format,jid))
            if response_schema_order != 'canonical':
                c.execute('UPDATE compute_jobs SET response_schema_order=? WHERE id=?',(response_schema_order,jid))
            if response_schema is not None:
                c.execute('UPDATE compute_jobs SET response_schema=? WHERE id=?',
                          (json.dumps(response_schema,sort_keys=True,separators=(',',':')),jid))
            if harness_envelope is not None:
                c.execute('UPDATE compute_jobs SET harness_envelope=? WHERE id=?',
                          (json.dumps(harness_envelope,sort_keys=True),jid))
            if idempotency_key is not None:
                c.execute('INSERT INTO compute_submission_keys VALUES(?,?,?,?)',(canonical_agent,key_hash,request_hash,jid))
            if _single_flight_id is not None:
                # The job, idempotency key and flight binding become visible
                # together. Cancellation and claims serialize with this commit.
                changed = c.execute(
                    "UPDATE compute_single_flights SET source_job_id=?,state='ACTIVE',request_json=NULL "
                    "WHERE id=? AND state='PENDING' AND source_job_id IS NULL",
                    (jid, _single_flight_id),
                )
                if changed.rowcount != 1:
                    raise ValueError("SINGLE_FLIGHT_SOURCE_BINDING_CONFLICT")
                self._event(c, jid, "single_flight_source_bound", {"flight_id": _single_flight_id})
            if _connection is not None:
                return {'id': jid}
        self.wake.set()
        return self.get(jid)

    @staticmethod
    def _validate_batch_jobs(jobs):
        if not isinstance(jobs, list) or not 1 <= len(jobs) <= MAX_BATCH_MEMBERS:
            raise ValueError('Batch must contain 1..100 jobs')
        for job in jobs:
            if (not isinstance(job, dict) or not {'agent', 'prompt'} <= job.keys()
                    or set(job) - set(BATCH_JOB_FIELDS)):
                raise ValueError('Invalid batch job fields')
            if (job.get('allow_cloud', False) is not False
                    or job.get('external_execution', False) is not False
                    or job.get('data_classification', 'LOCAL_ONLY') != 'LOCAL_ONLY'
                    or job.get('max_cost_usd', 0) != 0
                    or job.get('preferred_provider') is not None):
                raise ValueError('Batch requires local-only, zero-cost queue routing')
            if (not isinstance(job['agent'], str) or not isinstance(job['prompt'], str)
                    or len(job['agent']) > 80 or len(job['prompt']) > 120000):
                raise ValueError('Invalid batch job identity or prompt')
        try:
            encoded = json.dumps(jobs, ensure_ascii=False, sort_keys=True,
                                 allow_nan=False, separators=(',', ':')).encode('utf-8')
        except (TypeError, ValueError, UnicodeError, RecursionError):
            raise ValueError('Invalid batch JSON') from None
        if len(encoded) > MAX_BATCH_BYTES:
            raise ValueError('Batch manifest exceeds byte limit')
        return hashlib.sha256(encoded).hexdigest()

    def submit_batch(self, *, batch_key: str, jobs: list[dict]) -> dict:
        """Bind an ordered manifest and every ordinary job in one transaction."""
        if not isinstance(batch_key, str) or not re.fullmatch(r'[A-Za-z0-9._:-]{1,128}', batch_key):
            raise ValueError('Invalid batch key')
        digest = self._validate_batch_jobs(jobs)
        key_hash = hashlib.sha256(batch_key.encode()).hexdigest()
        with self.lock, self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            prior = c.execute('SELECT * FROM compute_batches WHERE key_sha256=?', (key_hash,)).fetchone()
            if prior:
                if prior['request_sha256'] != digest:
                    raise ValueError('BATCH_KEY_CONFLICT')
                return self._batch_status(c, prior['id'])
            batch_id = str(uuid.uuid4())
            c.execute('INSERT INTO compute_batches VALUES(?,?,?,?,?,NULL)',
                      (batch_id, key_hash, digest, len(jobs), utcnow()))
            for index, job in enumerate(jobs):
                row = self._submit(**job, _connection=c)
                c.execute('INSERT INTO compute_batch_jobs VALUES(?,?,?,?)', (batch_id, index, 1, row['id']))
            result = self._batch_status(c, batch_id)
        self.wake.set()
        return result

    @staticmethod
    def _batch_status(c, batch_id):
        batch = c.execute('SELECT id,member_count,created_at,cancelled_at FROM compute_batches WHERE id=?',
                          (batch_id,)).fetchone()
        if not batch:
            raise KeyError(batch_id)
        rows = c.execute("""SELECT m.member_index,m.generation,m.job_id,j.agent,j.status,j.attempts,
                                   j.local_inflight,j.cloud_inflight,j.lifecycle_state
                            FROM compute_batch_jobs m LEFT JOIN compute_jobs j ON j.id=m.job_id
                            WHERE m.batch_id=? ORDER BY m.member_index,m.generation""", (batch_id,)).fetchall()
        members = {}
        for row in rows:
            index = row['member_index']
            attempt = {'job_id': row['job_id'], 'generation': row['generation'],
                       'status': row['status'], 'attempts': row['attempts'],
                       'settlement_pending': row['lifecycle_state'] == 'SETTLEMENT_REQUIRED' or (
                           bool(row['local_inflight'] or row['cloud_inflight']) and row['status'] != 'running')}
            if row['status'] is None:
                raise ValueError('BATCH_RECEIPT_INTEGRITY')
            member = members.setdefault(index, {'member_index': index, 'history': []})
            if row['generation'] != len(member['history']) + 1:
                raise ValueError('BATCH_RECEIPT_INTEGRITY')
            member['history'].append(attempt)
            member.update(attempt, agent=row['agent'])
        if list(members) != list(range(batch['member_count'])):
            raise ValueError('BATCH_RECEIPT_INTEGRITY')
        counts = {}
        for member in members.values():
            status = member['status']
            counts[status] = counts.get(status, 0) + 1
        if any(attempt['settlement_pending'] for member in members.values() for attempt in member['history']):
            state = 'SETTLING'
        elif any(status not in TERMINAL for status in counts):
            state = 'ACTIVE'
        elif batch['cancelled_at']:
            state = 'CANCELLED'
        elif counts.get('completed') == batch['member_count']:
            state = 'COMPLETED'
        else:
            state = 'COMPLETED_WITH_FAILURES'
        return {**dict(batch), 'state': state, 'counts': counts, 'members': list(members.values())}

    def batch_status(self, batch_id):
        with self.connect(read_only=True) as c:
            c.execute('BEGIN')
            return self._batch_status(c, batch_id)

    def list_batches(self, limit=100, offset=0):
        with self.connect(read_only=True) as c:
            return [dict(row) for row in c.execute(
                'SELECT id,member_count,created_at,cancelled_at FROM compute_batches '
                'ORDER BY created_at DESC,id DESC LIMIT ? OFFSET ?', (max(1, min(100, limit)), max(0, offset)))]

    def cancel_batch(self, batch_id):
        with self.lock, self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            batch = self._batch_status(c, batch_id)
            if batch['state'] != 'COMPLETED':
                c.execute('UPDATE compute_batches SET cancelled_at=COALESCE(cancelled_at,?) WHERE id=?',
                          (utcnow(), batch_id))
                for member in batch['members']:
                    self.cancel_in_connection(c, member['job_id'])
            result = self._batch_status(c, batch_id)
        self.wake.set()
        return result

    def retry_batch(self, batch_id, job_ids):
        """One explicit successor per failed receipt; replay is a no-op."""
        if (not isinstance(job_ids, list) or not 1 <= len(job_ids) <= MAX_BATCH_MEMBERS
                or any(not isinstance(job_id, str) or not job_id for job_id in job_ids)
                or len(set(job_ids)) != len(job_ids)):
            raise ValueError('Invalid retry selection')
        with self.lock, self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            batch = self._batch_status(c, batch_id)
            if batch['cancelled_at']:
                raise ValueError('BATCH_CANCELLED')
            previous = {attempt['job_id']: member for member in batch['members'] for attempt in member['history']}
            for job_id in job_ids:
                member = previous.get(job_id)
                if member is None:
                    raise ValueError('BATCH_JOB_NOT_FOUND')
                if member['job_id'] != job_id:
                    continue
                if member['status'] != 'failed' or member['settlement_pending'] or member['generation'] != 1:
                    raise ValueError('BATCH_JOB_NOT_RETRYABLE')
                row = c.execute('SELECT * FROM compute_jobs WHERE id=?', (job_id,)).fetchone()
                request = {key: row[key] for key in BATCH_JOB_FIELDS}
                for key in ('allow_cloud', 'external_execution'):
                    request[key] = bool(request[key])
                request['response_schema'] = json.loads(request['response_schema']) if request['response_schema'] else None
                self._validate_batch_jobs([request])
                successor = self._submit(**request, _connection=c)
                c.execute('INSERT INTO compute_batch_jobs VALUES(?,?,?,?)',
                          (batch_id, member['member_index'], 2, successor['id']))
            result = self._batch_status(c, batch_id)
        self.wake.set()
        return result

    def cancel_submission(self, *, agent: str, idempotency_key: str, request_sha256: str) -> str | None:
        """Cancel one exact owned submission, including an intent not yet admitted.

        Serialize against submit's key-binding transaction. A missing receipt
        is not proof that admission cannot follow; retain the cancellation
        binding so a late submission cannot create a job.
        """
        canonical = canonical_agent_id(agent)
        if (not isinstance(idempotency_key, str)
                or not re.fullmatch(r'[A-Za-z0-9._:-]{1,128}', idempotency_key)
                or not isinstance(request_sha256, str)
                or not re.fullmatch(r'[0-9a-f]{64}', request_sha256)):
            raise ValueError('invalid cancellation binding')
        key_hash = hashlib.sha256(idempotency_key.encode()).hexdigest()
        job_id = None
        with self.lock, self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            prior = c.execute('SELECT request_sha256,job_id FROM compute_submission_keys WHERE agent=? AND key_sha256=?',
                              (canonical,key_hash)).fetchone()
            cancelled = c.execute('SELECT request_sha256 FROM compute_cancelled_submissions WHERE agent=? AND key_sha256=?',
                                  (canonical,key_hash)).fetchone()
            if ((prior and prior['request_sha256'] != request_sha256)
                    or (cancelled and cancelled['request_sha256'] != request_sha256)):
                raise ValueError('submission cancellation binding conflict')
            if prior:
                job_id = prior['job_id']
                self.cancel_in_connection(c, job_id)
            c.execute('INSERT INTO compute_cancelled_submissions VALUES(?,?,?,?) ON CONFLICT(agent,key_sha256) DO NOTHING',
                      (canonical,key_hash,request_sha256,utcnow()))
        self.wake.set()
        return job_id

    def cancel(self,job_id):
        with self.lock,self.connect() as c:
            self.cancel_in_connection(c, job_id)
        self.wake.set()
        return self.get(job_id)

    def cancel_in_connection(self, c, job_id):
        """Keep consumer cancellation and the final shared-job decision atomic."""
        row=c.execute('SELECT status,provider FROM compute_jobs WHERE id=?',(job_id,)).fetchone()
        if not row:raise KeyError(job_id)
        if row['status'] not in TERMINAL:
            c.execute("UPDATE compute_jobs SET status='cancelled',actual_cost_usd=CASE WHEN status='held' THEN 0 ELSE actual_cost_usd END,updated_at=?,completed_at=? WHERE id=?",(utcnow(),utcnow(),job_id))
            if self.policy.coordinated:
                c.execute("UPDATE compute_jobs SET lifecycle_state='CANCELLED' WHERE id=?", (job_id,))
            self._event(c,job_id,'cancelled',{'reason':'client cancellation'})

    def abort(self, job_id: str, error: str, *, expected_attempt: int | None = None) -> dict:
        """Mark a deadline-exceeded job terminal without claiming executor cleanup."""
        with self.lock, self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT * FROM compute_jobs WHERE id=?", (job_id,)).fetchone()
            if not row: raise KeyError(job_id)
            if expected_attempt is not None and row["attempts"] != expected_attempt:
                return dict(row)
            if row["status"] == "running":
                ts = utcnow()
                c.execute("UPDATE compute_jobs SET status='failed',error=?,lease_until=CASE WHEN local_inflight=1 OR cloud_inflight=1 THEN lease_until ELSE NULL END,updated_at=?,completed_at=? WHERE id=?",
                          (error, ts, ts, job_id))
                self._event(c, job_id, "aborted_deadline", {"error": error})
                if self.policy.coordinated:
                    c.execute("UPDATE compute_jobs SET lifecycle_state='TIMED_OUT' WHERE id=?", (job_id,))
        self.wake.set()
        return self.get(job_id)

    def approve(self, job_id: str, decision: str, actor: str, reason: str = "") -> dict:
        decision = decision.lower()
        if decision not in {"approved", "rejected"}: raise ValueError("decision must be approved or rejected")
        with self.lock, self.connect() as c:
            row=c.execute("SELECT status FROM compute_jobs WHERE id=?",(job_id,)).fetchone()
            if not row: raise KeyError(job_id)
            if row["status"] != "awaiting_approval": raise ValueError("job is not awaiting approval")
            status="queued" if decision == "approved" else "cancelled"
            ts=utcnow()
            c.execute("UPDATE compute_jobs SET status=?,approval_status=?,approval_reason=?,updated_at=?,completed_at=? WHERE id=?",
                      (status,decision,reason,ts,ts if status=="cancelled" else None,job_id))
            c.execute("INSERT INTO compute_approvals VALUES(?,?,?,?,?,?)",
                      (str(uuid.uuid4()),job_id,decision,actor,reason,ts))
            self._event(c,job_id,"approval_decision",{"decision":decision,"actor":actor,"reason":reason})
        return self.get(job_id)

    def submission_receipt(self, *, agent: str, idempotency_key: str, request_sha256: str, busy_timeout_ms: int = 15000) -> dict | None:
        """Read an exact committed admission binding without creating or replaying work.

        Missing keys are unknown, not permission to resubmit. The caller must own
        the expected request digest; this is not an external authorization API.
        """
        canonical = canonical_agent_id(agent)
        if (not isinstance(idempotency_key, str)
                or not re.fullmatch(r'[A-Za-z0-9._:-]{1,128}', idempotency_key)
                or not isinstance(request_sha256, str)
                or not re.fullmatch(r'[0-9a-f]{64}', request_sha256)):
            raise ValueError('invalid submission receipt binding')
        key_hash = hashlib.sha256(idempotency_key.encode()).hexdigest()
        with self.connect(read_only=True, busy_timeout_ms=busy_timeout_ms) as c:
            row = c.execute(
                'SELECT k.request_sha256,k.job_id,j.agent AS job_agent,j.status, '
                'EXISTS(SELECT 1 FROM compute_submission_keys other WHERE other.job_id=k.job_id '
                'AND (other.agent<>k.agent OR other.key_sha256<>k.key_sha256)) AS conflicting_key '
                'FROM compute_submission_keys k LEFT JOIN compute_jobs j ON j.id=k.job_id '
                'WHERE k.agent=? AND k.key_sha256=?', (canonical, key_hash)).fetchone()
            if row is None:
                return None
            if (row['request_sha256'] != request_sha256 or row['job_agent'] != canonical
                    or row['conflicting_key']):
                raise ValueError('submission receipt binding conflict')
            return {'job_id': row['job_id'], 'agent': canonical,
                    'request_sha256': request_sha256, 'status': row['status']}

    def get(self, job_id: str) -> dict:
        with self.connect(read_only=True) as c: row=c.execute("SELECT * FROM compute_jobs WHERE id=?",(job_id,)).fetchone()
        if not row: raise KeyError(job_id)
        return dict(row)

    def update_progress(self, job_id: str, result: str, *, expected_attempt: int | None = None) -> bool:
        """Expose bounded partial model output while a job remains running."""
        if not isinstance(result, str) or len(result) > 128000:
            return False
        with self.lock, self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            if self._single_flight_table_present(c) and c.execute(
                "SELECT 1 FROM compute_single_flights WHERE source_job_id=?", (job_id,),
            ).fetchone():
                return False
            changed=c.execute(
                "UPDATE compute_jobs SET result=?,updated_at=? WHERE id=? AND status='running' AND (? IS NULL OR attempts=?)",
                (result,utcnow(),job_id,expected_attempt,expected_attempt),
            ).rowcount
        return changed==1

    def list(self, status: str | None = None, limit: int = 100) -> list[dict]:
        with self.connect() as c:
            if status: rows=c.execute("SELECT * FROM compute_jobs WHERE status=? ORDER BY priority DESC,created_at LIMIT ?",(status,min(limit,500))).fetchall()
            else: rows=c.execute("SELECT * FROM compute_jobs ORDER BY created_at DESC LIMIT ?",(min(limit,500),)).fetchall()
        return [dict(r) for r in rows]

    def dispatchable_ids(self, limit: int = 500, *, include_batches: bool = True) -> list[str]:
        """Read only eligible identities; never spend scan budget on occupied jobs."""
        with self.connect(read_only=True) as c:
            rows = c.execute(
                """SELECT id FROM compute_jobs
                WHERE status='queued' AND local_inflight=0 AND cloud_inflight=0
                AND NOT EXISTS (SELECT 1 FROM compute_agent_admission a WHERE a.held=1 AND a.agent=compute_jobs.agent)
                AND (? OR NOT EXISTS (SELECT 1 FROM compute_batch_jobs m WHERE m.job_id=compute_jobs.id))
                ORDER BY priority DESC,created_at,rowid LIMIT ?""",
                (include_batches, max(0, min(limit, 500))),
            ).fetchall()
        return [row["id"] for row in rows]

    def iter_dispatchable_ids(self):
        """Page a finite priority scan without retaining a read lock during work."""
        with self.connect(read_only=True) as c:
            high = c.execute("SELECT COALESCE(MAX(rowid),0) FROM compute_jobs").fetchone()[0]
        cursor = None
        while True:
            query = """SELECT id,priority,created_at,rowid FROM compute_jobs
                WHERE status='queued' AND local_inflight=0 AND cloud_inflight=0 AND rowid<=?
                AND NOT EXISTS (SELECT 1 FROM compute_agent_admission a WHERE a.held=1 AND a.agent=compute_jobs.agent)"""
            params = [high]
            if cursor is not None:
                priority, created, rowid = cursor
                query += """ AND (priority<? OR (priority=? AND
                    (created_at>? OR (created_at=? AND rowid>?))))"""
                params.extend([priority, priority, created, created, rowid])
            with self.connect(read_only=True) as c:
                rows = c.execute(query + " ORDER BY priority DESC,created_at,rowid LIMIT 500", params).fetchall()
            if not rows:
                return
            cursor = tuple(rows[-1])[1:]
            for row in rows:
                yield row[0]

    def record_worker_heartbeat(self, source_revision: str, state: str) -> None:
        """Monotonic native worker tick with fixed vocabulary; no free text."""
        if not isinstance(source_revision, str) or not source_revision.strip():
            source_revision = "UNKNOWN"
        if state not in {"IDLE", "ACTIVE"}:
            state = "IDLE"
        with self.connect() as c:
            c.execute(
                "INSERT INTO backend_worker_heartbeat VALUES(1,?,?,1,?) "
                "ON CONFLICT(id) DO UPDATE SET source_revision=excluded.source_revision,"
                "last_tick_epoch=excluded.last_tick_epoch,"
                "tick_sequence=backend_worker_heartbeat.tick_sequence+1,"
                "state=excluded.state",
                (source_revision, time.time(), state),
            )

    def _daily_spend(self, c: sqlite3.Connection) -> float:
        """Conservative admission accounting, not provider-confirmed billing."""
        row=c.execute("SELECT COALESCE(SUM(COALESCE(actual_cost_usd,estimated_cost_usd)),0) FROM compute_jobs WHERE julianday(completed_at)>=julianday('now','-1 day')").fetchone()
        return float(row[0] or 0)

    @staticmethod
    def estimate_cost(row: sqlite3.Row, provider: Provider) -> float:
        estimated_input=max(1,len(row["prompt"].encode())+16)
        estimated_output=provider.max_output_tokens
        try:
            exact=(Decimal(provider.maximum_charge_usd) if provider.maximum_charge_usd is not None else
                   (Decimal(estimated_input)*Decimal(str(provider.input_cost_per_mtok))
                   +Decimal(estimated_output)*Decimal(str(provider.output_cost_per_mtok)))/Decimal(1_000_000))
            if not exact.is_finite() or exact < 0:
                return math.inf
            reserved=float(exact)
            if not math.isfinite(reserved):
                return math.inf
            # SQLite stores REAL. Persist an upper bound so the protected
            # provider admission never sees less than the queue reserved.
            if Decimal(str(reserved)) < exact:
                reserved=math.nextafter(reserved, math.inf)
            if Decimal(str(reserved)) < exact:
                return math.inf
            return reserved
        except (InvalidOperation, ValueError, TypeError, OverflowError):
            return math.inf

    def reserve_cloud_chain(self, *, agent: str, requests: list[dict],
                            timeout_seconds: float, binding: dict,
                            task_class: str = 'classification') -> list[dict]:
        """Atomically hold at most two trusted requests before any disclosure.

        Held jobs are invisible to ordinary workers. Their caps count against
        daily admission; only a targeted claim can dispatch one. A never-claimed
        hold expires unspent, whereas running/ambiguous work retains its cap.
        """
        actor = canonical_agent_id(agent)
        if actor != agent or actor == 'prime' or not 1 <= len(requests) <= 2:
            raise ValueError('invalid cloud reservation identity')
        if task_class not in {'classification', 'question_answering'}:
            raise ValueError('invalid cloud reservation task scope')
        if type(timeout_seconds) not in (int, float) or not math.isfinite(timeout_seconds) or not 0 < timeout_seconds <= 30:
            raise ValueError('invalid cloud reservation timeout')
        if self.policy.max_job_cost_usd <= 0 or self.policy.daily_cost_ceiling_usd <= 0:
            raise ValueError('zero cloud cost ceiling disables cloud reservation')
        prepared = []
        from .tier_router import classify_for_cloud
        for request in requests:
            provider, prompt = request['provider'], request['prompt']
            cap = Decimal(str(request['max_cost_usd']))
            if (provider.kind != 'cloud' or not classify_for_cloud('CLOUD_PERMITTED', prompt)
                    or not cap.is_finite() or not 0 < cap <= Decimal(str(self.policy.max_job_cost_usd))):
                raise ValueError('invalid cloud reservation scope or cap')
            estimate = self.estimate_cost({'prompt': prompt}, provider)
            if Decimal(str(estimate)) > cap:
                raise ValueError('cloud reservation cap is insufficient')
            prepared.append((str(uuid.uuid4()), provider, prompt, float(cap), estimate))
        with self.lock, self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            if c.execute("SELECT 1 FROM compute_events WHERE event_type='cloud_reserved' AND json_extract(details_json,'$.parent_task_id')=? LIMIT 1",
                         (binding.get('parent_task_id'),)).fetchone():
                raise ValueError('cloud request already reserved')
            reserved = c.execute("SELECT COALESCE(SUM(estimated_cost_usd),0) FROM compute_jobs WHERE status IN ('running','held')").fetchone()[0]
            if self._daily_spend(c) + reserved + sum(item[4] for item in prepared) > self.policy.daily_cost_ceiling_usd:
                raise ValueError('daily cloud cost ceiling reached')
            ts = utcnow()
            for jid, provider, prompt, cap, estimate in prepared:
                c.execute("""INSERT INTO compute_jobs
                    (id,agent,prompt,priority,model_role,model,ram_mb,vram_mb,timeout_seconds,max_retries,
                     max_cost_usd,allow_cloud,external_execution,status,approval_status,provider,
                     estimated_cost_usd,actual_cost_usd,lease_until,created_at,updated_at,
                     preferred_provider,data_classification,task_class)
                    VALUES(?,?,?,50,'deep',?,0,0,?,0,?,1,0,'held','not_required',?, ?,NULL,?,?,?,?,'CLOUD_PERMITTED',?)""",
                    (jid, actor, prompt, provider.model, timeout_seconds, cap, provider.name,
                     estimate, time.time() + timeout_seconds + 30, ts, ts, provider.name, task_class))
                self._event(c, jid, 'cloud_reserved', binding)
        return [self.get(item[0]) for item in prepared]

    @staticmethod
    def _active_jobs(c: sqlite3.Connection):
        return c.execute("""SELECT provider,agent,ram_mb,vram_mb,priority,cloud_inflight FROM compute_jobs
            WHERE status='running' OR cloud_inflight=1 OR local_inflight=1""").fetchall()

    def _route(self, c: sqlite3.Connection, row: sqlite3.Row, providers: list[Provider], *,
               direct_local=False, active: list[sqlite3.Row] | None = None) -> tuple[Provider | None,str,float]:
        local_names={p.name for p in providers if p.kind=="local"}
        if row['preferred_provider']:
            providers=[p for p in providers if p.name==row['preferred_provider']]
        if direct_local:
            # Direct requests share the existing local model service. Its own
            # one-resident-model / one-inference configuration owns physical
            # scheduling. Legacy journal admission must not starve an Owner
            # request while a coaching session immediately submits its next job.
            # Keep per-request model/memory requirements and cloud cost rules.
            for p in providers:
                if p.kind!='local' or p.concurrency<1:continue
                if row['ram_mb']>min(p.ram_mb,self.policy.local_ram_mb):continue
                if row['vram_mb']>min(p.vram_mb,self.policy.local_vram_mb):continue
                if row['model'] and row['model']!=p.model:continue
                if not row['model'] and row['model_role']!='auto' and not p.name.endswith('-'+row['model_role']):continue
                return p,'direct local request; model service owns inference scheduling',0
        if active is None:
            active = self._active_jobs(c)
        if len(active)>=self.policy.global_concurrency:return None,"global concurrency limit",0
        def identity(value: str) -> str:
            try: return canonical_agent_id(value)
            except RegistryError: return value
        if sum(1 for x in active if identity(x["agent"])==row["agent"])>=self.policy.per_agent_concurrency:return None,"per-agent concurrency limit",0
        used_ram=sum(int(x["ram_mb"]) for x in active if x["provider"] in local_names)
        used_vram=sum(int(x["vram_mb"]) for x in active if x["provider"] in local_names)
        # Reserve a worker for Owner-critical work, regardless of whether the
        # other workers are executing local or cloud jobs. A cloud fallback
        # must not bypass the reserve after local capacity is exhausted.
        background_at_limit=(self.policy.background_concurrency>0 and
            row["priority"]<PRIORITIES["critical"] and
            sum(1 for x in active if x["priority"]<PRIORITIES["critical"])
            >=self.policy.background_concurrency)
        if background_at_limit:return None,"owner inference reserve",0
        local=[]
        for p in providers:
            if p.kind!="local":continue
            if sum(1 for x in active if x["provider"]==p.name)>=p.concurrency:continue
            if row["ram_mb"]+used_ram>min(p.ram_mb,self.policy.local_ram_mb):continue
            if row["vram_mb"]+used_vram>min(p.vram_mb,self.policy.local_vram_mb):continue
            if row["model"] and row["model"]!=p.model:continue
            if not row["model"] and row["model_role"]!="auto" and not p.name.endswith("-"+row["model_role"]):continue
            local.append(p)
        if local:return local[0],"local capacity available",0
        if not row["allow_cloud"]:
            return None,"local capacity unavailable; cloud not permitted",0
        # A zero global budget disables cloud dispatch, even when a provider
        # advertises zero or has an unpopulated price estimate. Local work remains eligible.
        if self.policy.max_job_cost_usd <= 0 or self.policy.daily_cost_ceiling_usd <= 0:
            return None,"zero cloud cost ceiling disables cloud dispatch",0
        from .tier_router import classify_for_cloud
        if not classify_for_cloud(row['data_classification'],row['prompt']):return None,'data locality excludes cloud',0
        waited=max(0,time.time()-datetime.fromisoformat(row["created_at"]).timestamp())
        hard_need=row["vram_mb"]>self.policy.local_vram_mb or bool(row["model"] and not any(p.model==row["model"] for p in providers if p.kind=="local"))
        if not hard_need and waited<self.policy.cloud_wait_seconds:return None,"waiting for local capacity before cloud fallback",0
        for p in providers:
            if p.kind!="cloud":continue
            if sum(1 for x in active if x['cloud_inflight'] or x['provider'] not in local_names) >= self.policy.cloud_concurrency:
                return None,"cloud request capacity limit",0
            if p.explicit_selection_required and row['preferred_provider'] != p.name:continue
            if sum(1 for x in active if x["provider"]==p.name)>=p.concurrency:continue
            if row["model"] and row["model"]!=p.model:continue
            if not row["model"] and row["model_role"] not in {"auto","deep"}:continue
            estimate=self.estimate_cost(row,p)
            if estimate>row["max_cost_usd"]:return None,"estimated job cost exceeds job ceiling",estimate
            reserved=c.execute("SELECT COALESCE(SUM(estimated_cost_usd),0) FROM compute_jobs WHERE status IN ('running','held') AND id!=?", (row['id'],)).fetchone()[0]
            if self._daily_spend(c)+reserved+estimate>self.policy.daily_cost_ceiling_usd:return None,"daily cloud cost ceiling reached",estimate
            return p,("local VRAM/model insufficient" if hard_need else "local wait threshold exceeded"),estimate
        return None,"no eligible provider",0

    def _effective_priority(self, row: sqlite3.Row, now_epoch: float) -> float:
        """Age noncritical work without displacing the Owner-critical lane."""
        if row["priority"] >= PRIORITIES["critical"]:
            return float(PRIORITIES["critical"])
        waited = max(0.0, now_epoch - datetime.fromisoformat(row["created_at"]).timestamp())
        if self.policy.coordinated and waited >= self.policy.starvation_interval_seconds * 6:
            # Bounded aging can eventually outrank a continuous interactive
            # stream; active work is never preempted.
            return 101.0
        intervals = int(waited // self.policy.starvation_interval_seconds)
        boost = min(
            self.policy.starvation_boost_cap,
            intervals * self.policy.starvation_boost_per_interval,
        )
        return float(min(PRIORITIES["critical"] - 1, row["priority"] + boost))

    def _require_current_guardian(self, c):
        # A worker created before guardian installation, or launched without
        # its configuration, must not acquire new execution authority.
        if self.guardian is None:
            from .resource_guardian import durable_guardian_required
            if durable_guardian_required(c):
                raise PermissionError("Installed resource guardian requires configured admission")

    @traced('queue.claim',{'component':'compute-queue','operation':'claim'})
    def claim(self, worker_id: str, providers: list[Provider], *, held_job_id: str | None = None) -> dict | None:
        with self.lock, self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            self._require_current_guardian(c)
            claim_time = time.time()
            if self.policy.coordinated:
                from .home_eco import resource_observation
                if resource_observation()['admission'] in {'WAITING_FOR_CAPACITY', 'INVALID_CONFIGURATION'}:
                    return None
            c.create_function(
                "effective_priority", 2,
                lambda priority, created_at: self._effective_priority(
                    {"priority": priority, "created_at": created_at}, claim_time
                ),
            )
            # Rank the complete queue, then stream rows to bound Python memory.
            # A blocked oldest job must not conceal eligible work in its lane.
            # Equal timestamps must tie-break by insertion order (rowid), never
            # by the random job id, so FIFO scheduling stays deterministic.
            where = "status='queued'" if held_job_id is None else "status='held' AND id=?"
            bindings = [] if held_job_id is None else [held_job_id]
            where += " AND local_inflight=0 AND cloud_inflight=0"
            if self.policy.coordinated:
                where += " AND not_before <= ?"
                bindings.append(claim_time)
                where += " AND COALESCE(lifecycle_state,'QUEUED') NOT IN ('PAUSED','BLOCKED')"
            cursor=c.execute("""SELECT * FROM compute_jobs WHERE """ + where + """
                ORDER BY effective_priority(priority,created_at) DESC,
                         priority DESC,created_at,rowid""", bindings)
            def candidates():
                while rows := cursor.fetchmany(1000):
                    yield from rows
            flight_table = self._single_flight_table_present(c)
            active = None
            for row in candidates():
                if flight_table and not self._single_flight_source_fresh(c, row['id']):
                    self.cancel_in_connection(c, row['id'])
                    self._event(c, row['id'], 'single_flight_expired_before_claim', {})
                    continue
                if row['status'] == 'held' and row['lease_until'] <= claim_time:
                    continue
                # Revalidate persisted identities under the current registry before
                # admission. Never reinterpret a retired legacy ID as a new role.
                try:
                    canonical = canonical_agent_id(row["agent"])
                except RegistryError:
                    c.execute("UPDATE compute_jobs SET status='failed',error='agent retired or unregistered',updated_at=?,completed_at=? WHERE id=?",
                              (utcnow(), utcnow(), row["id"]))
                    self._event(c, row["id"], "registry_denied", {"agent": row["agent"]})
                    continue
                if canonical != row["agent"]:
                    self._event(c, row["id"], "registry_migrated", {"from": row["agent"], "to": canonical})
                    c.execute("UPDATE compute_jobs SET agent=? WHERE id=?", (canonical, row["id"]))
                    row = c.execute("SELECT * FROM compute_jobs WHERE id=?", (row["id"],)).fetchone()
                from .background_admission import agent_admission_held
                if agent_admission_held(c, canonical):
                    continue
                # BEGIN IMMEDIATE excludes other writers. Unclaimed candidates
                # have neither inflight flag; their cancellation, registry
                # migration or budget denial cannot occupy/release a slot.
                if active is None:
                    active = self._active_jobs(c)
                provider,reason,estimate=self._route(c,row,providers,active=active)
                if not provider:
                    if "cost ceiling" in reason or "job ceiling" in reason:
                        c.execute("UPDATE compute_jobs SET status='budget_blocked',route_reason=?,estimated_cost_usd=?,updated_at=?,completed_at=? WHERE id=?",
                                  (reason,estimate,utcnow(),utcnow(),row["id"]))
                        self._event(c,row["id"],"budget_blocked",{"reason":reason,"estimate":estimate})
                    continue
                ts=utcnow();lease=time.time()+row["timeout_seconds"]+30
                if self.guardian is not None:
                    decision = self.guardian.admit(c, dict(row), provider)
                    # The admission extension owns its accounting decision.
                    # Refresh if it declines and this transaction continues.
                    active = None
                    if not decision.admitted:
                        continue
                changed=c.execute("""UPDATE compute_jobs SET status='running',provider=?,route_reason=?,estimated_cost_usd=?,
                             actual_cost_usd=NULL,input_tokens=NULL,output_tokens=NULL,
                             lease_until=?,cloud_inflight=?,attempts=attempts+1,started_at=COALESCE(started_at,?),updated_at=? WHERE id=? AND status IN ('queued','held')""",
                          (provider.name,reason,estimate,lease,int(provider.kind=='cloud'),ts,ts,row["id"]))
                if changed.rowcount:
                    if self.guardian is not None and provider.kind == 'local':
                        c.execute("UPDATE compute_jobs SET local_inflight=1 WHERE id=?", (row['id'],))
                    if self.policy.coordinated:
                        from .home_eco import ExecutionBudget
                        budget = ExecutionBudget.for_job(dict(row))
                        timing = json.loads(row['timings_json'] or '{}')
                        queued_at = timing.get('queued_at')
                        wait_source = 'TIMINGS_QUEUED_AT'
                        if type(queued_at) not in (int, float) or not math.isfinite(queued_at):
                            queued_at = datetime.fromisoformat(row['created_at']).timestamp()
                            wait_source = 'JOB_CREATED_AT'
                        timing.update(admitted_at=claim_time,
                                      queue_wait_seconds=max(0, claim_time-queued_at),
                                      queue_wait_source=wait_source,
                                      budget=asdict(budget))
                        c.execute("UPDATE compute_jobs SET lifecycle_state='ADMITTED',timings_json=?,local_inflight=?,lease_until=?,started_at=? WHERE id=?",
                                  (json.dumps(timing), int(provider.kind == 'local'), claim_time+budget.total+30, ts, row['id']))
                        self._event(c, row['id'], 'lifecycle', {'phase': 'ADMITTED', 'queue_wait_seconds': timing['queue_wait_seconds']})
                    self._event(c,row["id"],"claimed",{"worker":worker_id,"provider":provider.name,"reason":reason})
                    return dict(c.execute("SELECT * FROM compute_jobs WHERE id=?",(row["id"],)).fetchone())
                active = None
        return None

    @traced('queue.claim',{'component':'compute-queue','operation':'claim-direct'})
    def claim_direct(self, job_id: str, providers: list[Provider]) -> dict | None:
        """Route and start one named job immediately; it never rests queued."""
        if self.policy.coordinated:
            # A caller cannot bypass HOME_ECO priority/admission by choosing a
            # particular ID. The shared worker claims the next eligible job.
            self.wake.set()
            return None
        with self.lock, self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            self._require_current_guardian(c)
            row = c.execute("SELECT * FROM compute_jobs WHERE id=? AND status='queued' AND local_inflight=0 AND cloud_inflight=0", (job_id,)).fetchone()
            if row is None:
                return None
            if self.guardian is None and c.execute(
                'SELECT 1 FROM compute_batch_jobs WHERE job_id=?', (job_id,)
            ).fetchone():
                return None
            if (self._single_flight_table_present(c)
                    and not self._single_flight_source_fresh(c, job_id)):
                self.cancel_in_connection(c, job_id)
                self._event(c, job_id, "single_flight_expired_before_claim", {})
                return None
            try:
                canonical = canonical_agent_id(row["agent"])
            except RegistryError:
                c.execute("UPDATE compute_jobs SET status='failed',error='agent retired or unregistered',updated_at=?,completed_at=? WHERE id=?",
                          (utcnow(), utcnow(), row["id"]))
                self._event(c, row["id"], "registry_denied", {"agent": row["agent"]})
                return None
            if canonical != row["agent"]:
                self._event(c, row["id"], "registry_migrated", {"from": row["agent"], "to": canonical})
                c.execute("UPDATE compute_jobs SET agent=? WHERE id=?", (canonical, row["id"]))
                row = c.execute("SELECT * FROM compute_jobs WHERE id=?", (row["id"],)).fetchone()
            from .background_admission import agent_admission_held
            if agent_admission_held(c, canonical):
                return None
            provider, reason, estimate = self._route(c, row, providers, direct_local=True)
            if not provider:
                if "cost ceiling" in reason or "job ceiling" in reason:
                    c.execute("UPDATE compute_jobs SET status='budget_blocked',route_reason=?,estimated_cost_usd=?,updated_at=?,completed_at=? WHERE id=?",
                              (reason, estimate, utcnow(), utcnow(), row["id"]))
                    self._event(c, row["id"], "budget_blocked", {"reason": reason, "estimate": estimate})
                return None
            ts = utcnow()
            if self.guardian is not None:
                decision = self.guardian.admit(c, dict(row), provider)
                if not decision.admitted:
                    return None
            lease = time.time() + row["timeout_seconds"] + 30
            changed = c.execute("""UPDATE compute_jobs SET status='running',provider=?,route_reason=?,estimated_cost_usd=?,
                             actual_cost_usd=NULL,input_tokens=NULL,output_tokens=NULL,
                             lease_until=?,cloud_inflight=?,attempts=attempts+1,started_at=COALESCE(started_at,?),updated_at=?
                             WHERE id=? AND status='queued'""",
                          (provider.name, reason, estimate, lease, int(provider.kind == 'cloud'), ts, ts, row["id"]))
            if changed.rowcount:
                if self.guardian is not None and provider.kind == 'local':
                    c.execute("UPDATE compute_jobs SET local_inflight=1 WHERE id=?", (row['id'],))
                self._event(c, row["id"], "claimed", {"worker": "direct", "provider": provider.name, "reason": reason})
                return dict(c.execute("SELECT * FROM compute_jobs WHERE id=?", (row["id"],)).fetchone())
        return None

    @traced('queue.finish',{'component':'compute-queue','operation':'finish'})
    def finish(self, job_id: str, *, result: str = "", error: str = "", input_tokens: int = 0,
               output_tokens: int = 0, actual_cost_usd: float = 0.0, retryable: bool = True,
               model_load_ns: int = 0, inference_ns: int = 0,
                inference_receipt: dict | None = None, timing_metrics: dict | None = None,
                expected_attempt: int | None = None) -> dict:
        # Invalid reported charges are unknown, never free. Retain the existing
        # reservation fallback and do not persist nonfinite numbers in receipts.
        if actual_cost_usd is not None and (not finite_real(actual_cost_usd) or actual_cost_usd < 0):
            actual_cost_usd = None
        with self.lock, self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row=c.execute("SELECT * FROM compute_jobs WHERE id=?",(job_id,)).fetchone()
            if not row: raise KeyError(job_id)
            if expected_attempt is not None and row["attempts"] != expected_attempt:
                raise ValueError("stale execution attempt")
            uncertain = self._uncertain_local_request(c, row)
            if uncertain:
                # Client cleanup does not establish server-side termination.
                # Keep the slot even when the logical result is terminal.
                self._hold_uncertain_local(c, row)
                return dict(c.execute('SELECT * FROM compute_jobs WHERE id=?', (job_id,)).fetchone())
            if row['status'] == 'cancelled' or (row['cloud_inflight'] and row['status'] in TERMINAL):
                # Only the trusted worker/executor calls finish after its HTTP
                # coroutine and cancellation cleanup have settled. Cancellation
                # itself cannot free a still-running request slot. Unknown remote
                # billing remains reserved; this records client-request cleanup.
                cost = row['actual_cost_usd'] if actual_cost_usd is None else max(0.0, float(actual_cost_usd))
                c.execute("UPDATE compute_jobs SET cloud_inflight=0,local_inflight=0,lease_until=NULL,actual_cost_usd=?,input_tokens=?,output_tokens=?,updated_at=? WHERE id=?",
                          (cost, input_tokens, output_tokens, utcnow(), job_id))
                self._event(c, job_id, 'terminal_cloud_execution_settled', {'cost_usd': cost})
                return dict(c.execute('SELECT * FROM compute_jobs WHERE id=?', (job_id,)).fetchone())
            if row["status"]!="running": raise ValueError("job is not running")
            # Qualification-only single-flight sources cannot dispatch.
            # Neither successful nor failed finishes may persist model output.
            single_flight_source = self._single_flight_table_present(c) and c.execute(
                "SELECT 1 FROM compute_single_flights WHERE source_job_id=?",
                (job_id,),
            ).fetchone() is not None
            if single_flight_source:
                error = error or "SINGLE_FLIGHT_RUNTIME_BINDING_REQUIRED"
                retryable = False
                result = None
                inference_receipt = None
                if row["inference_receipt"] is not None:
                    c.execute("UPDATE compute_jobs SET inference_receipt=NULL WHERE id=?", (job_id,))
            if self.policy.coordinated:
                timing = json.loads(row['timings_json'] or '{}')
                timing.update(timing_metrics or {})
                timing['execution_finished_at'] = time.time()
                c.execute('UPDATE compute_jobs SET timings_json=? WHERE id=?', (json.dumps(timing), job_id))
            if inference_receipt is not None:
                c.execute('UPDATE compute_jobs SET inference_receipt=? WHERE id=?',
                          (json.dumps(inference_receipt,sort_keys=True,separators=(',',':'),allow_nan=False),job_id))
            cost=None if actual_cost_usd is None else max(0.0,float(actual_cost_usd)); ts=utcnow()
            budget_cost=row['estimated_cost_usd'] if cost is None else cost
            over=budget_cost>row["max_cost_usd"] or self._daily_spend(c)+budget_cost>self.policy.daily_cost_ceiling_usd
            if over: status="budget_blocked"; error=error or "actual cost ceiling reached"
            elif error and retryable and row["attempts"]<=row["max_retries"]: status="queued"
            elif error: status="failed"
            else: status="completed"
            # Streamed progress is already durable. A terminal exception with
            # no replacement answer must not erase that accepted partial output.
            if not single_flight_source and error and not result and row['result']:
                result = row['result']
            c.execute("""UPDATE compute_jobs SET status=?,result=?,error=?,actual_cost_usd=?,input_tokens=?,output_tokens=?,
                         provider=CASE WHEN ?='queued' THEN NULL ELSE provider END,cloud_inflight=0,local_inflight=0,lease_until=NULL,updated_at=?,completed_at=? WHERE id=?""",
                      (status,result,error,cost,None if input_tokens is None else int(input_tokens),None if output_tokens is None else int(output_tokens),status,ts,ts if status in TERMINAL else None,job_id))
            self._event(c,job_id,status,{"error":error,"cost_usd":cost,"attempt":row["attempts"],
                                       "model_load_ns":model_load_ns,"inference_ns":inference_ns})
            if self.guardian is not None:
                self.guardian.record_outcome(c, dict(row), cost)
            if self.policy.coordinated:
                phase = 'QUEUED' if status == 'queued' else status.upper()
                if status == 'queued':
                    timing['queued_at'] = time.time()
                    c.execute('UPDATE compute_jobs SET timings_json=? WHERE id=?',
                              (json.dumps(timing), job_id))
                if error and 'TIMEOUT' in error:
                    phase = 'TIMED_OUT'
                # Owner efficiency stage: no artificial retry delay. Bounded
                # attempts still apply; the wake event advances work at once.
                delay = 0
                c.execute('UPDATE compute_jobs SET lifecycle_state=?,not_before=? WHERE id=?',
                          (phase, time.time()+delay, job_id))
                self._event(c, job_id, 'lifecycle', {'phase': phase, 'retry_backoff_seconds': delay})
        # Completion frees capacity immediately for the existing dispatcher;
        # resource deferral must not introduce a polling-sized extra wait.
        self.wake.set()
        return self.get(job_id)

    def recover_expired(self) -> int:
        with self.lock, self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            # A lease is a scheduling deadline, not evidence that a local
            # executor or its backend has stopped. Keep recorded ownership.
            held=c.execute("SELECT id FROM compute_jobs WHERE status='held' AND lease_until<?", (time.time(),)).fetchall()
            for row in held:
                c.execute("UPDATE compute_jobs SET status='cancelled',actual_cost_usd=0,lease_until=NULL,error='undispatched reservation expired',updated_at=?,completed_at=? WHERE id=?",
                          (utcnow(), utcnow(), row['id']))
                self._event(c, row['id'], 'reservation_expired', {'dispatched': False})
            rows=c.execute("SELECT * FROM compute_jobs WHERE status='running' AND lease_until<?",(time.time(),)).fetchall()
            for row in rows:
                request_state = self._local_request_state(c, row)
                status="queued" if not row['allow_cloud'] and row["attempts"]<=row["max_retries"] and request_state in {'UNTRACKED','PRE_DISPATCH'} else "failed"
                # Worker expiry cannot prove HTTP cleanup. Cloud identity and
                # occupancy survive until its trusted executor actually settles;
                # cost remains unknown/reserved and no replay is authorized.
                c.execute("UPDATE compute_jobs SET status=?,provider=CASE WHEN cloud_inflight=1 OR local_inflight=1 THEN provider ELSE NULL END,lease_until=NULL,error='worker lease expired',updated_at=?,completed_at=? WHERE id=?",
                          (status,utcnow(),utcnow() if status=="failed" else None,row["id"]))
                self._event(c,row["id"],"lease_expired",{"next_status":status,"local_settlement_required":bool(row["local_inflight"])})
                if row['local_inflight']:
                    if request_state == 'PRE_DISPATCH':
                        # The status transition and release share the dispatch
                        # fence transaction: a delayed executor cannot send.
                        c.execute("""UPDATE compute_jobs SET local_inflight=0,provider=NULL,
                            lifecycle_state=? WHERE id=? AND attempts=?""",
                            ('RECOVERING' if status=='queued' else 'FAILED',row['id'],row['attempts']))
                        self._event(c,row['id'],'local_pre_dispatch_reconciled',{
                            'attempt':row['attempts'],'scope':'NO_AUTHORIZED_REQUEST',
                            'replay_authorized':status=='queued'})
                    elif request_state == 'UNCERTAIN':
                        # Re-read the logical state after the lease transition.
                        current = c.execute("SELECT * FROM compute_jobs WHERE id=?", (row['id'],)).fetchone()
                        self._hold_uncertain_local(c, current)
                    else:
                        c.execute("UPDATE compute_jobs SET lifecycle_state='SETTLEMENT_REQUIRED' WHERE id=?", (row['id'],))
                elif self.policy.coordinated and not row['cloud_inflight']:
                    c.execute('UPDATE compute_jobs SET lifecycle_state=? WHERE id=?',
                              ('RECOVERING' if status == 'queued' else 'FAILED', row['id']))
            # A matching closed response establishes completion of the one
            # authorized request, not model unloading or successful result
            # persistence. Reconcile only non-running expired/held attempts.
            reconciled = 0
            expired_ids = {row['id'] for row in rows}
            for row in c.execute("""SELECT * FROM compute_jobs
                WHERE local_inflight=1 AND cloud_inflight=0 AND status!='running'
                  AND (lifecycle_state='SETTLEMENT_REQUIRED' OR lease_until<?)""",
                (time.time(),)).fetchall():
                request_state = self._local_request_state(c, row)
                if request_state == 'PRE_DISPATCH' and row['status'] in TERMINAL:
                    # Terminal status already fences a delayed wire dispatch.
                    # Exact protocol evidence proves this attempt never sent.
                    c.execute("""UPDATE compute_jobs SET local_inflight=0,lease_until=NULL,
                        lifecycle_state=upper(status),updated_at=? WHERE id=? AND attempts=?""",
                        (utcnow(),row['id'],row['attempts']))
                    self._event(c,row['id'],'local_pre_dispatch_reconciled',{
                        'attempt':row['attempts'],'scope':'NO_AUTHORIZED_REQUEST',
                        'replay_authorized':False})
                    reconciled += int(row['id'] not in expired_ids)
                    continue
                if request_state != 'RESPONSE_OBSERVED':
                    continue
                ts = utcnow()
                c.execute("""UPDATE compute_jobs SET local_inflight=0,lease_until=NULL,
                    status=CASE WHEN status='queued' THEN 'failed' ELSE status END,
                    lifecycle_state=CASE WHEN status='queued' THEN 'FAILED' ELSE upper(status) END,
                    error=CASE WHEN status='queued' THEN 'LOCAL_RESULT_NOT_COMMITTED' ELSE error END,
                    completed_at=COALESCE(completed_at,?),updated_at=?
                    WHERE id=? AND attempts=?""", (ts,ts,row['id'],row['attempts']))
                self._event(c,row['id'],'local_request_reconciled',{
                    'attempt':row['attempts'],'scope':'COMPLETED_REQUEST_ONLY',
                    'backend_wide_quiescence':False,'result_success_inferred':False,'replay_authorized':False})
                reconciled += int(row['id'] not in expired_ids)
        if rows or held or reconciled:
            self.wake.set()
        return len(rows) + len(held) + reconciled

    def requeue_orphaned_local(self, job_ids: list[str], *, reason: str = "worker process restarted") -> int:
        """Requeue named local jobs whose worker process was restarted.

        This is called only with jobs owned by a durable workflow during startup
        recovery. Cloud jobs are never replayed because remote side effects cannot
        be proven absent.
        """
        ids = [str(job_id) for job_id in job_ids if job_id]
        if not ids:
            return 0
        placeholders = ",".join("?" for _ in ids)
        with self.lock, self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            rows = c.execute(
                f"""SELECT id FROM compute_jobs
                WHERE id IN ({placeholders}) AND status='running'
                  AND allow_cloud=0 AND cloud_inflight=0 AND local_inflight=0""",
                tuple(ids),
            ).fetchall()
            for row in rows:
                c.execute(
                    """UPDATE compute_jobs SET status='queued',provider=NULL,lease_until=NULL,
                    error=?,updated_at=?,completed_at=NULL WHERE id=? AND status='running'
                    AND allow_cloud=0 AND cloud_inflight=0 AND local_inflight=0""",
                    (reason[:200], utcnow(), row["id"]),
                )
                self._event(c, row["id"], "orphaned_worker_requeued", {"reason": reason[:200]})
        self.wake.set()
        return len(rows)

    def metrics(self) -> dict:
        with self.connect() as c:
            statuses={r[0]:r[1] for r in c.execute("SELECT status,COUNT(*) FROM compute_jobs GROUP BY status")}
            spend=self._daily_spend(c)
            running=[dict(r) for r in c.execute("SELECT id,agent,provider,ram_mb,vram_mb,started_at FROM compute_jobs WHERE status='running'")]
            inflight=[dict(r) for r in c.execute("SELECT id,agent,provider,status,lease_until FROM compute_jobs WHERE cloud_inflight=1")]
            stages=[dict(r) for r in c.execute("SELECT id,agent,lifecycle_state,local_inflight,timings_json FROM compute_jobs WHERE status IN ('queued','running') OR local_inflight=1")]
            oldest=c.execute("SELECT min(created_at) FROM compute_jobs WHERE status='queued' AND local_inflight=0 AND cloud_inflight=0").fetchone()[0]
            settlement_required = c.execute("""SELECT count(*) FROM compute_jobs
                WHERE local_inflight=1 AND lifecycle_state='SETTLEMENT_REQUIRED'""").fetchone()[0]
            resource_guardian = self.guardian.status(c) if self.guardian is not None else {'configured': False}
            if self.guardian is None:
                from .resource_guardian import durable_guardian_required
                if durable_guardian_required(c):
                    resource_guardian['admission'] = 'INSTALLED_GUARDIAN_CONFIGURATION_REQUIRED'
            resource_estimates = self.guardian.estimates(c) if self.guardian is not None else []
        return {"statuses":statuses,"running":running,"cloud_inflight":inflight,"daily_spend_usd":spend,"policy":asdict(self.policy),
                'inference_lifecycle': stages, 'actual_local_slot_owners': sum(r['local_inflight'] for r in stages),
                'oldest_queued_at': oldest, 'local_settlement_required': settlement_required,
                'resource_guardian': resource_guardian, 'resource_estimates': resource_estimates}

    def transition(self, job_id: str, phase: str, *, expected_attempt: int | None = None) -> None:
        if not self.policy.coordinated:
            return
        allowed = {'MODEL_LOADING', 'INFERENCING', 'POSTPROCESSING', 'PERSISTING'}
        if phase not in allowed:
            raise ValueError('Invalid execution phase')
        with self.lock, self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            row = c.execute('SELECT status,lifecycle_state,timings_json,attempts FROM compute_jobs WHERE id=?', (job_id,)).fetchone()
            if (not row or row['status'] != 'running' or row['lifecycle_state'] == phase or
                    (expected_attempt is not None and row['attempts'] != expected_attempt)):
                return
            timing = json.loads(row['timings_json'] or '{}')
            timing[phase.lower()+'_at'] = time.time()
            c.execute('UPDATE compute_jobs SET lifecycle_state=?,timings_json=? WHERE id=?',
                      (phase, json.dumps(timing), job_id))
            self._event(c, job_id, 'lifecycle', {'phase': phase})

    def settle_local(self, job_id: str, *, expected_attempt: int | None = None) -> None:
        """Release ownership only after the executing HTTP coroutine settled."""
        with self.lock, self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT id,attempts,status,provider,local_inflight,lifecycle_state FROM compute_jobs WHERE id=?", (job_id,)).fetchone()
            if not row or not row['local_inflight'] or (expected_attempt is not None and row['attempts'] != expected_attempt):
                return
            if row['lifecycle_state'] == 'SETTLEMENT_REQUIRED' and expected_attempt is None:
                raise ValueError("exact execution attempt required for expired ownership")
            if self._uncertain_local_request(c, row):
                self._hold_uncertain_local(c, row)
                return
            c.execute("""UPDATE compute_jobs SET local_inflight=0,
                provider=CASE WHEN status='queued' THEN NULL ELSE provider END,
                lifecycle_state=CASE WHEN lifecycle_state='SETTLEMENT_REQUIRED'
                  THEN CASE WHEN status='queued' THEN 'RECOVERING' ELSE upper(status) END ELSE lifecycle_state END
                WHERE id=?""", (job_id,))
            self._event(c,job_id,'local_executor_settled',{'attempt':row['attempts'],'scope':'CLIENT_EXECUTOR_ONLY'})
        self.wake.set()


class WorkerPool:
    def __init__(self, queue: JobQueue, providers: list[Provider], execute: Callable[[dict,Provider],dict],
                 on_complete: Callable[[str], None] | None = None,
                 on_reap: Callable[[], None] | None = None):
        self.queue,self.providers,self.execute=queue,providers,execute
        self.on_complete=on_complete
        self.on_reap=on_reap
        try:
            self.pace=min(60.0,max(0.0,float(os.getenv("ORQEVIA_QUEUE_PACE_SECONDS","0"))))
        except (TypeError,ValueError):
            self.pace=0.0
        try:
            self.deep_spacing=min(300.0,max(0.0,float(os.getenv("ORQEVIA_DEEP_JOB_SPACING_SECONDS","0"))))
        except (TypeError,ValueError):
            self.deep_spacing=0.0
        self.stop_event=threading.Event(); self.threads:list[threading.Thread]=[]
        self._lifecycle_lock = threading.Lock()

    def start(self) -> None:
        with self._lifecycle_lock:
            self.threads = [thread for thread in self.threads if thread.is_alive()]
            if self.threads:
                if self.stop_event.is_set():
                    record_counter('orqevia.queue.restart_deferred', 1, {'component': 'compute-queue'})
                return
            # A stopped pool can restart only after all prior executors drain.
            self.stop_event.clear()
            for index in range(self.queue.policy.global_concurrency):
                t=threading.Thread(target=self._run,args=(f"worker-{index+1}",),daemon=True);t.start();self.threads.append(t)
            t=threading.Thread(target=self._reap_loop,args=("reaper",),daemon=True);t.start();self.threads.append(t)

    def _reap_loop(self, name: str) -> None:
        """Independent stale-job reaper: recovers wedged/dead workers even when
        every worker thread is blocked inside a generation."""
        while not self.stop_event.is_set():
            try:
                self.queue.recover_expired()
            except Exception:
                record_counter('orqevia.queue.recovery_failures', 1, {'component': 'compute-queue', 'mode': 'worker'})
            if self.on_reap is not None:
                try:
                    self.on_reap()
                except Exception:
                    record_counter('orqevia.objective.reconciliation_failures', 1, {'component': 'compute-queue'})
            self.stop_event.wait(15)

    def stop(self) -> None:
        with self._lifecycle_lock:
            self.stop_event.set()
            self.queue.wake.set()
            for t in self.threads:
                if t is not threading.current_thread():
                    t.join(timeout=3)
            # A bounded join is not proof that a running executor stopped.
            self.threads = [thread for thread in self.threads if thread.is_alive()]
            if self.threads:
                record_counter('orqevia.queue.shutdown_draining', 1, {'component': 'compute-queue'})

    def _run(self, worker_id: str) -> None:
        while not self.stop_event.is_set():
            self.queue.wake.clear()
            try:
                self.queue.recover_expired()
                job=self.queue.claim(worker_id,self.providers)
            except Exception:
                # A transient admission/database error must not kill the only
                # worker. Preserve queue state; retry after bounded backoff.
                record_counter('orqevia.queue.admission_failures', 1, {'component': 'compute-queue', 'mode': 'worker'})
                self.stop_event.wait(1)
                continue
            if not job:
                self.queue.wake.wait(5 if self.queue.policy.coordinated else .5)
                continue
            provider=next(p for p in self.providers if p.name==job["provider"])
            attempt = job['attempts']
            if self.deep_spacing>0 and job.get("model_role","") in {"deep","evaluator"}:
                self.stop_event.wait(self.deep_spacing)
            started=time.perf_counter()
            outcome='ERROR'
            with span('agent.job.execute',{'component':'compute-queue','provider':provider.name,
                                          'job_type':job.get('task_class','auto')}) as current:
                try:
                    if self.queue.policy.coordinated:
                        from .home_eco import ExecutionBudget
                        deadline = ExecutionBudget.for_job(job).total
                    else:
                        deadline=max(30,int(job.get("timeout_seconds") or 300))
                    with ThreadPoolExecutor(max_workers=1) as executor:
                        future=executor.submit(self.execute,job,provider)
                        try:
                            result=future.result(timeout=deadline+30)
                        except FutureTimeout as exc:
                            self.queue.record_execution_failure(job['id'], exc, provider.kind, expected_attempt=attempt)
                            self.queue.abort(job["id"], 'EXTERNAL_EXECUTION_TIMEOUT' if provider.kind == 'cloud' else 'LOCAL_EXECUTION_TIMEOUT', expected_attempt=attempt)
                            outcome='TIMEOUT'
                            current.set_attribute('status','TIMEOUT')
                            continue
                    self.queue.transition(job['id'], 'PERSISTING', expected_attempt=attempt)
                    try:
                        self.queue.finish(job["id"],expected_attempt=attempt,**result)
                    except ValueError:
                        current_job = self.queue.get(job['id'])
                        if current_job['status'] == 'running' and current_job['attempts'] == attempt:
                            raise
                        outcome='ALREADY_TERMINAL'
                    else:
                        outcome='OK'
                    current.set_attribute('status',outcome)
                except (Exception, CancelledError) as exc:
                    current.set_attribute('status','ERROR')
                    self.queue.record_execution_failure(job['id'], exc, provider.kind, expected_attempt=attempt)
                    if provider.kind=='cloud':
                        # Unknown billing remains reserved; no blind replay of an
                        # ambiguous external request, and no raw upstream error body.
                        from .provider_runtime import ProviderFailure
                        code=exc.code if isinstance(exc,ProviderFailure) else 'EXTERNAL_EXECUTION_FAILED'
                        try:
                            self.queue.finish(job['id'],error=code,retryable=False,expected_attempt=attempt,
                                actual_cost_usd=None,input_tokens=None,output_tokens=None)
                        except ValueError:
                            pass
                    else:
                        try:
                            timeout = isinstance(exc, TimeoutError)
                            self.queue.finish(job["id"],expected_attempt=attempt,error='LOCAL_EXECUTION_TIMEOUT' if timeout else 'LOCAL_EXECUTION_FAILED',retryable=not isinstance(exc,(PermissionError, TimeoutError, CancelledError)))
                        except ValueError:
                            pass
                finally:
                    # ThreadPoolExecutor shutdown has completed before this
                    # finally block. A timed-out cloud call is not replayable;
                    # its actual charge is unknown, not zero.
                    if outcome == 'TIMEOUT' and provider.kind == 'cloud':
                        try:
                            self.queue.finish(job['id'], expected_attempt=attempt, actual_cost_usd=None, input_tokens=None, output_tokens=None)
                        except Exception:
                            record_counter('orqevia.queue.settlement_failures', 1, {'component': 'compute-queue', 'mode': 'worker'})
                    self.queue.settle_local(job['id'], expected_attempt=attempt)
                    attributes={'component':'compute-queue','provider':provider.name,
                                'job_type':job.get('task_class','auto'),'status':outcome}
                    record_counter('orqevia.agent.jobs',1,attributes)
                    record_duration('orqevia.agent.job.duration',(time.perf_counter()-started)*1000,attributes)
            # The optional knowledge adapter runs only after the authoritative
            # terminal transaction. Its outage cannot change execution status.
            if self.on_complete is not None:
                try:
                    if self.queue.get(job['id'])['status'] == 'completed':
                        self.on_complete(job['id'])
                except Exception:
                    record_counter('orqevia.collective.publication_failures',1,{'component':'collective-board'})
                    try:
                        with self.queue.lock,self.queue.connect() as connection:
                            self.queue._event(connection,job['id'],'collective_publication_unavailable',{'retry':'bounded_reconciliation'})
                    except Exception:
                        pass
            if self.pace>0:
                self.stop_event.wait(self.pace)
