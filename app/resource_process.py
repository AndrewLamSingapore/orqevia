"""Opt-in execution adapter for owned build/test processes, using existing state.

No scheduler, daemon, deployment hold, cloud submission or unregistered-process
control. Callers retain their workflow/checkpoint/artifact authority.
"""

from __future__ import annotations

from dataclasses import asdict
from contextlib import contextmanager
import hashlib
import math
import json
import os
import platform
from pathlib import Path
import sqlite3
import subprocess
import time
import uuid

from .resource_guardian import Workload, active_queue_memory_bytes, reconcile_undispatched_inference


@contextmanager
def connect(path):
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA busy_timeout=5000")
    try:
        with db:
            yield db
    finally:
        db.close()


def _alive(row):
    if row["pid"] is None:
        # A crash between spawn and PID persistence cannot prove that no child
        # exists. Keep this reservation visible for checkpoint reconciliation.
        return True
    import psutil

    try:
        process = psutil.Process(row["pid"])
        return process.is_running() and abs(process.create_time() - row["process_started"]) < 0.01
    except (psutil.NoSuchProcess, psutil.AccessDenied, TypeError):
        # AccessDenied cannot prove a process has exited and must not release
        # capacity for an overlapping replacement.
        return True if isinstance(row["process_started"], (int, float)) and psutil.pid_exists(row["pid"]) else False


def _stop_owned(process):
    """Cancel only this process and its descendants, retaining exit evidence."""
    import psutil

    try:
        parent = psutil.Process(process.pid)
        owned = parent.children(recursive=True) + [parent]
    except psutil.NoSuchProcess:
        return
    for child in reversed(owned):
        try:
            child.terminate()
        except psutil.NoSuchProcess:
            pass
    _, pending = psutil.wait_procs(owned, timeout=2)
    for child in pending:
        try:
            child.kill()
        except psutil.NoSuchProcess:
            pass
    process.wait(timeout=3)


def run_guarded(
    guardian,
    database,
    command,
    *,
    workload: Workload,
    work_key,
    timeout_seconds,
    cwd=None,
    cancel_event=None,
    output=None,
    environment=None,
):
    import psutil  # Existing project dependency; verify before starting a child.

    if workload.inference or workload.lane not in {"tools", "build"}:
        raise ValueError("This adapter runs registered tool/build processes only")
    if not isinstance(command, (list, tuple)) or not command or any(not isinstance(a, str) for a in command):
        raise ValueError("Explicit argv required; shell execution is not accepted")
    if not isinstance(work_key, str) or not 1 <= len(work_key) <= 256:
        raise ValueError("Explicit logical workflow identity required")
    if type(timeout_seconds) not in (int, float) or not 0 < timeout_seconds <= 86400:
        raise ValueError("Finite execution deadline required")
    if "host_system" in guardian.profile.data:
        volume = Path(guardian.profile.data["host_metrics_path"]).parent
        if Path(cwd or os.getcwd()).resolve().stat().st_dev != volume.stat().st_dev:
            raise ValueError("Tool working directory is outside the qualified volume")
    request = {
        "argv": list(command),
        "workload": asdict(workload),
        "timeout": timeout_seconds,
        "cwd": str(Path(cwd or os.getcwd()).resolve()),
        "environment": environment or {},
    }
    digest = hashlib.sha256(json.dumps(request, sort_keys=True, allow_nan=False).encode()).hexdigest()
    key = hashlib.sha256(work_key.encode()).hexdigest()
    permit = uuid.uuid4().hex
    with connect(database) as db:
        guardian.install(db)
        db.commit()
        db.execute("BEGIN IMMEDIATE")
        prior = db.execute("SELECT * FROM compute_resource_process_keys WHERE key_hash=?", (key,)).fetchone()
        if prior:
            if prior["request_hash"] != digest:
                raise ValueError("Logical workflow identity conflicts with the original request")
            permit_row = db.execute(
                "SELECT * FROM compute_resource_permits WHERE id=?", (prior["permit_id"],)
            ).fetchone()
            if prior["receipt_json"] is None and permit_row is not None and not _alive(permit_row):
                db.execute(
                    "UPDATE compute_resource_permits SET state='ORPHAN_EXITED' WHERE id=?", (prior["permit_id"],)
                )
                receipt = {
                    "status": "RECOVERY_REQUIRED",
                    "permit_id": prior["permit_id"],
                    "reason": "Owner wrapper exited; reconcile existing artifacts before a distinct retry",
                }
            else:
                receipt = (
                    json.loads(prior["receipt_json"])
                    if prior["receipt_json"]
                    else {"status": "IN_PROGRESS", "permit_id": prior["permit_id"]}
                )
            return {**receipt, "replayed": True, "stdout_retained": False}
        reconcile_undispatched_inference(db, guardian.clock())
        # Reconcile only owned permits. A deadline alone cannot prove that a
        # live orphan stopped. Never kill it or start an overlapping duplicate.
        rows = db.execute("SELECT * FROM compute_resource_permits WHERE state IN ('RESERVED','RUNNING')").fetchall()
        for row in rows:
            if row["lane"] != "inference" and not _alive(row):
                db.execute("UPDATE compute_resource_permits SET state='ORPHAN_EXITED' WHERE id=?", (row["id"],))
        rows = db.execute("SELECT * FROM compute_resource_permits WHERE state IN ('RESERVED','RUNNING')").fetchall()
        state = db.execute("SELECT mode,recovering FROM compute_resource_policy WHERE id=1").fetchone()
        active = sum(row["lane"] == workload.lane for row in rows)
        reserved = sum(row["memory_bytes"] for row in rows)
        # Existing inference ownership is shared with this adapter's memory
        # accounting. It is never enrolled as another tool worker.
        reserved += active_queue_memory_bytes(db, guardian.profile.data.get("model_memory_bytes", {}))
        decision = guardian.profile.decide(
            guardian.observe(),
            workload,
            mode=state["mode"],
            active=active,
            reserved_bytes=reserved,
            recovering=bool(state["recovering"]),
            now=guardian.clock(),
        )
        db.execute("UPDATE compute_resource_policy SET recovering=? WHERE id=1", (int(decision.recovering),))
        if not decision.admitted:
            return {"status": "DEFERRED", "decision": asdict(decision), "replayed": False}
        now = time.time()
        db.execute(
            "INSERT INTO compute_resource_permits VALUES(?,?,?,?,NULL,NULL,?,?,?)",
            (
                permit,
                workload.lane,
                workload.peak_memory_bytes,
                workload.cpu_threads,
                "RESERVED",
                now + timeout_seconds + 10,
                now,
            ),
        )
        db.execute("INSERT INTO compute_resource_process_keys VALUES(?,?,?,NULL)", (key, digest, permit))
    started = time.perf_counter()
    process = None
    peak_rss = 0
    cpu_seconds = 0.0
    affinity_applied = False
    observed_samples = 0
    receipt = {"permit_id": permit, "status": "FAILED_TO_START", "replayed": False, "command_sha256": digest,
               "executor_system": platform.system(), "execution_scope": "EXECUTOR_OS_NOT_PHYSICAL_HOST",
               "process_started": False}
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        process = subprocess.Popen(
            list(command),
            cwd=cwd,
            env=environment,
            stdout=output,
            stderr=output,
            creationflags=flags,
            start_new_session=os.name != "nt",
        )
        receipt["process_started"] = True
        try:
            owned = psutil.Process(process.pid)
            process_started = owned.create_time()
        except psutil.NoSuchProcess:
            owned, process_started = None, None
        try:
            eligible = owned.cpu_affinity() if owned is not None else []
            owned.cpu_affinity(eligible[: workload.cpu_threads])
            affinity_applied = len(owned.cpu_affinity()) <= workload.cpu_threads
            if workload.priority < 100:
                owned.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if os.name == "nt" else 10)
        except (AttributeError, OSError, psutil.Error):
            pass
        with connect(database) as db:
            db.execute(
                "UPDATE compute_resource_permits SET pid=?,process_started=?,state='RUNNING' WHERE id=?",
                (process.pid, process_started, permit),
            )
        reason = None
        while process.poll() is None:
            rss, cpu = 0, 0.0
            try:
                for child in [owned, *owned.children(recursive=True)] if owned is not None else []:
                    try:
                        rss += child.memory_info().rss
                        observed_samples += 1
                        times = child.cpu_times()
                        cpu += times.user + times.system
                    except psutil.Error:
                        pass
            except psutil.Error:
                pass
            peak_rss, cpu_seconds = max(peak_rss, rss), max(cpu_seconds, cpu)
            if cancel_event is not None and cancel_event.is_set():
                reason = "CANCELLED"
            elif time.perf_counter() - started >= timeout_seconds:
                reason = "EXECUTION_TIMEOUT"
            elif workload.peak_memory_bytes and peak_rss > workload.peak_memory_bytes:
                reason = "DECLARED_MEMORY_BUDGET_EXCEEDED"
            if reason:
                _stop_owned(process)
                break
            try:
                process.wait(timeout=0.05)
            except subprocess.TimeoutExpired:
                pass
        code = process.wait(timeout=3)
        receipt.update(status=reason or ("COMPLETED" if code == 0 else "FAILED"), exit_code=code)
    except Exception as error:
        receipt["failure_type"] = type(error).__name__
        if process is not None and process.poll() is None:
            try:
                _stop_owned(process)
            except (OSError, psutil.Error, subprocess.TimeoutExpired) as cleanup_error:
                receipt["cancellation_failure_type"] = type(cleanup_error).__name__
    finally:
        settled = process is None or process.poll() is not None
        if not settled:
            receipt["status"] = "CANCELLATION_PENDING"
        receipt.update(
            elapsed_seconds=time.perf_counter() - started,
            recorded_at=time.time(),
            peak_process_tree_rss_bytes=peak_rss if observed_samples else None,
            sampled_process_tree_cpu_seconds=cpu_seconds if observed_samples else None,
            cpu_affinity_applied=affinity_applied,
            observed_process_samples=observed_samples,
            metrics_scope="SAMPLED_PROCESS_TREE_RSS_NOT_UNIQUE_PHYSICAL_MEMORY",
            cloud_submission=False,
            owner_pause_changed=False,
        )
        with connect(database) as db:
            db.execute(
                "UPDATE compute_resource_permits SET state=? WHERE id=?",
                (receipt["status"] if settled else "RUNNING", permit),
            )
            db.execute(
                "UPDATE compute_resource_process_keys SET receipt_json=? WHERE key_hash=?",
                (json.dumps(receipt, separators=(",", ":")), key),
            )
    return receipt

def recorded_operations(path, *, now=None):
    """Bounded, read-only summary of existing host-owned tool/build receipts."""
    now = time.time() if now is None else now
    result = {"status": "UNAVAILABLE", "scope": "RECORDED_GUARDED_OPERATIONS_NOT_LIVE_HEALTH",
              "reason": "OPERATION_STORE_UNAVAILABLE", "records": [], "unqualified_records": 0,
              "has_more": False}
    path = Path(path)
    if not path.is_file():
        return result
    db = None
    try:
        db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.2)
        deadline = time.monotonic() + 0.2
        db.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
        rows = db.execute(
            """SELECT p.id,p.lane,p.state,CASE WHEN length(k.receipt_json)<=8192 THEN k.receipt_json END
               FROM compute_resource_process_keys k JOIN compute_resource_permits p ON p.id=k.permit_id
               WHERE p.lane IN ('tools','build') AND k.receipt_json IS NOT NULL
               ORDER BY p.created_at DESC,p.id DESC LIMIT 17"""
        ).fetchall()
    except (OSError, ValueError, sqlite3.Error):
        return result
    finally:
        if db is not None:
            db.close()
    result.update(status="OBSERVED", reason=None, has_more=len(rows)>16)
    from .host_metrics import _unique_json

    for permit, lane, state, raw in rows[:16]:
        try:
            receipt = _unique_json(raw)
            status = receipt["status"]
            started = receipt["process_started"]
            recorded_at = receipt["recorded_at"]
            elapsed = receipt["elapsed_seconds"]
            samples = receipt["observed_process_samples"]
            exit_code = receipt.get("exit_code")
            if (receipt["permit_id"] != permit or receipt["execution_scope"] != "EXECUTOR_OS_NOT_PHYSICAL_HOST"
                    or receipt["executor_system"] not in ("Windows", "Linux", "Darwin")
                    or status not in ("COMPLETED", "FAILED", "FAILED_TO_START", "CANCELLED",
                                      "EXECUTION_TIMEOUT", "DECLARED_MEMORY_BUDGET_EXCEEDED", "CANCELLATION_PENDING")
                    or state != ("RUNNING" if status == "CANCELLATION_PENDING" else status)
                    or type(started) is not bool or type(receipt["cpu_affinity_applied"]) is not bool
                    or type(recorded_at) not in (int, float) or not 0 < recorded_at <= now+5
                    or type(elapsed) not in (int, float) or not math.isfinite(elapsed) or elapsed < 0
                    or type(samples) is not int or samples < 0
                    or exit_code is not None and type(exit_code) is not int
                    or status == "COMPLETED" and (not started or exit_code != 0)):
                raise ValueError("Invalid recorded execution")
            rss = receipt.get("peak_process_tree_rss_bytes")
            cpu = receipt.get("sampled_process_tree_cpu_seconds")
            if (samples == 0 and (rss is not None or cpu is not None)
                    or samples > 0 and (type(rss) is not int or rss < 0 or type(cpu) not in (int,float)
                                        or not math.isfinite(cpu) or cpu < 0)):
                raise ValueError("Invalid sampled capacity")
            result["records"].append({
                "lane": lane, "status": status, "executor_system": receipt["executor_system"],
                "execution_scope": receipt["execution_scope"], "process_started": started,
                "recorded_at": recorded_at, "elapsed_seconds": elapsed, "exit_code": exit_code,
                "observed_process_samples": samples, "peak_process_tree_rss_bytes": rss,
                "sampled_process_tree_cpu_seconds": cpu, "cpu_affinity_applied": receipt["cpu_affinity_applied"],
            })
        except (TypeError, KeyError, ValueError, OverflowError, RecursionError):
            result["unqualified_records"] += 1
    if result["unqualified_records"]:
        result["status"] = "PARTIAL"
        result["reason"] = "LEGACY_OR_INVALID_RECEIPT"
    return result
