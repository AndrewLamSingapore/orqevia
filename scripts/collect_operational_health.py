"""Bounded, content-free producer for the existing Windows host sampler hook.

Run only through the fixed sibling PowerShell wrapper. No daemon, admission
guard, model generation, private application HTTP probe, application import,
or runtime mutation is performed. Docker commands observe existing metadata,
stores and the connectors' own published readiness endpoints.
"""

from __future__ import annotations

import json
import math
import os
import re
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("C:/ProgramData/ABEX/ORQEVIAHostMetrics")
CANARY_ROOT = Path("C:/Users/Admin/Documents/ABEX/operations/permanent-readiness-20261017")
DOCKER = "C:/Program Files/Docker/Docker/resources/bin/docker.exe"
ORIGIN = "https://localhost:8443"
GATEWAY_HTTPS_URL = "https://127.0.0.1:8445/health"
TUNNEL_PUBLIC_ROUTES = {
    "cloudflared": "https://jarvis.lamjarvis.com/pwa/",
    "cloudflared-dual": "https://orqevia.lamjarvis.com/pwa/",
}
CLOUDFLARE_EDGE_STATUSES = {200, 301, 302, 303, 307, 308, 403}
SERVICES = {
    "backend": (
        "orqevia-epoch-20261016-backend-1",
        {"backend-health": "DOCKER_HEALTHCHECK", "backend-readiness": "DEPENDENCY"},
    ),
    "interface": ("orqevia-epoch-20261016-interface-1", {"interface-https": "HTTPS_READINESS"}),
    "ollama": ("orqevia-epoch-20261016-ollama-1", {"model-inventory": "DEPENDENCY"}),
    "intelligence": ("orqevia-intelligence-1", {"intelligence-https": "HTTPS_READINESS"}),
    "coaching": ("orqevia-coaching-coaching-1", {"controller-heartbeat": "DEPENDENCY"}),
    "otel-collector": ("orqevia-epoch-20261016-otel-collector-1", {"otel-export": "TELEMETRY"}),
    "integration-gateway": ("orqevia-epoch-20261016-integration-gateway-1", {"gateway-https": "HTTPS_READINESS"}),
    "cloudflared": (
        "orqevia-epoch-20261016-cloudflared-1",
        {"tunnel-connection": "DEPENDENCY", "tunnel-https": "HTTPS_READINESS"},
    ),
    "cloudflared-dual": (
        "orqevia-epoch-20261016-cloudflared-dual-1",
        {"tunnel-connection": "DEPENDENCY", "tunnel-https": "HTTPS_READINESS"},
    ),
}
INSPECT_FORMAT = (
    '{"container_id":{{json .Id}},"name":{{json .Name}},"process_state":{{json .State.Status}},'
    '"started_at":{{json .State.StartedAt}},"network_mode":{{json .HostConfig.NetworkMode}},'
    '"source_revision":{{json (index .Config.Labels "org.opencontainers.image.revision")}},'
    '"docker_health":{{with (index .State "Health")}}{{json .Status}}{{else}}null{{end}},'
    '"health_observations":[{{with (index .State "Health")}}{{range $i,$r:=.Log}}{{if $i}},{{end}}'
    '{"observed_at":{{json $r.End}},"exit_code":{{$r.ExitCode}}}{{end}}{{end}}]}'
)
BACKEND_READ = """
import datetime,hashlib,json,math,os,pathlib,sqlite3
def read(path,sql):
    c=sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=1)
    try:
        c.execute('PRAGMA query_only=ON'); return c.execute(sql).fetchone()
    finally: c.close()
def stamp(value):
    if not isinstance(value,str): return None
    value=datetime.datetime.fromisoformat(value.replace('Z','+00:00'))
    return value.timestamp() if value.tzinfo else None
def progress(path,now):
    c=sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=1)
    try:
        c.execute('PRAGMA query_only=ON')
        rows=c.execute('''SELECT id,started_at,updated_at,lease_until,
            CASE WHEN typeof(result)='text' AND length(result) BETWEEN 1 AND 128000
                AND length(CAST(result AS BLOB)) BETWEEN 1 AND 512000 THEN result END,
            CASE WHEN typeof(timings_json)='text' AND length(timings_json) BETWEEN 1 AND 16384
                THEN timings_json END FROM compute_jobs WHERE status='running' AND lifecycle_state='INFERENCING'
            AND local_inflight=1 AND cloud_inflight=0 ORDER BY updated_at DESC LIMIT 32''')
        candidates=[]
        for job_id,started_at,updated_at,lease,result,timing_raw in rows:
            try:
                started,updated=stamp(started_at),stamp(updated_at)
                if started is None or updated is None or updated <= started: continue
                if not -5 <= now-updated <= 120: continue
                if not isinstance(job_id,str) or not 1 <= len(job_id) <= 128: continue
                if not isinstance(result,str) or not 1 <= len(result) <= 128000 or '\\x00' in result or not result.strip(): continue
                if type(lease) not in (int,float) or not math.isfinite(lease) or lease <= now: continue
                if not isinstance(timing_raw,str) or len(timing_raw)>16384: continue
                timing=json.loads(timing_raw)
                admitted=timing['admitted_at']; inferencing=timing['inferencing_at']; total=timing['budget']['total']
                if any(type(value) not in (int,float) or not math.isfinite(value)
                       for value in (admitted,inferencing,total)): continue
                if not 0 < total <= 88320 or abs(started-admitted)>5 or now < admitted: continue
                if not admitted <= inferencing <= updated or updated <= admitted or abs(lease-(admitted+total+30))>1: continue
                lease_key=json.dumps([job_id,started_at,admitted,lease],separators=(',',':'),allow_nan=False)
                candidates.append({'updated_at':updated_at,'started_at':started_at,
                    'job_key_sha256':hashlib.sha256(job_id.encode()).hexdigest(),
                    'lease_key_sha256':hashlib.sha256(lease_key.encode()).hexdigest(),
                    'result_sha256':hashlib.sha256(result.encode()).hexdigest(),'result_characters':len(result),
                    'validation':'VALID_LOCAL_INFERENCING_CURRENT_LEASE'})
            except (ValueError,TypeError,KeyError,OverflowError,UnicodeError):
                continue
        return candidates
    except (sqlite3.Error,ValueError):
        pass
    finally: c.close()
    return []
captured=None
try:
    root=pathlib.Path(os.getenv('ORQEVIA_DATA_DIR','/data'))
    queue=pathlib.Path(os.getenv('ORQEVIA_COMPUTE_QUEUE_DB',str(root/'compute-queue.db')))
    queue_count=read(queue,'SELECT COUNT(*) FROM compute_jobs')[0]
    objective_path=pathlib.Path(os.getenv('ORQEVIA_DATA_DIR','/data'))/'objectives.db'
    objective_count=read(objective_path,'SELECT COUNT(*) FROM objectives')[0]
    execution=read(queue,'SELECT MAX(started_at),MAX(completed_at) FROM compute_jobs')
    heartbeat=None
    try:
        row=read(queue,'SELECT source_revision,last_tick_epoch,tick_sequence,state FROM backend_worker_heartbeat WHERE id=1')
        if row is not None:
            heartbeat={'source_revision':row[0],'tick_epoch':row[1],'tick_sequence':row[2],'state':row[3]}
    except (sqlite3.Error,ValueError):
        heartbeat=None
    captured=datetime.datetime.now(datetime.timezone.utc).timestamp()
    model_keys=('ORQEVIA_FAST_MODEL','ORQEVIA_DEEP_MODEL','ORQEVIA_EVALUATOR_MODEL','ORQEVIA_EMBED_MODEL')
    result={'database_read':True,'queue_record_count':queue_count,'objective_record_count':objective_count,
        'worker_started_at':execution[0], 'worker_completed_at':execution[1],
        'worker_progress_samples':progress(queue,captured), 'runtime_revision':os.getenv('ORQEVIA_RUNTIME_REVISION',''),
        'worker_heartbeat':heartbeat,
        'required_models':list(dict.fromkeys(os.getenv(k,'') for k in model_keys if os.getenv(k,'')))}
except (OSError,sqlite3.Error,ValueError): result={'database_read':False}
result['observed_at']=(datetime.datetime.fromtimestamp(captured,datetime.timezone.utc)
    if captured is not None else datetime.datetime.now(datetime.timezone.utc)).isoformat()
print(json.dumps(result))
"""
COACHING_READ = """
import json,pathlib,sqlite3
c=sqlite3.connect(pathlib.Path('/data/agent-coaching.db').as_uri()+'?mode=ro',uri=True,timeout=1)
try:
    c.execute('PRAGMA query_only=ON')
    row=c.execute('SELECT source_revision,last_tick_epoch FROM coaching_controller WHERE id=1').fetchone()
    print(json.dumps({'source_revision':row[0],'tick_epoch':row[1]} if row else {}))
finally: c.close()
"""
TUNNEL_READY_READ = """
import json,urllib.request,urllib.error
name=NAME
try:
    with urllib.request.urlopen('http://'+name+':2000/ready',timeout=3) as response:
        data=json.loads(response.read())
    print(json.dumps({'ready':data.get('status')==200 and type(data.get('readyConnections')) is int and data.get('readyConnections')>=1,
        'status':data.get('status'),'ready_connections':data.get('readyConnections'),'connector_id':data.get('connectorId')}))
except Exception as exc:
    print(json.dumps({'ready':False,'error':type(exc).__name__}))
"""


def iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


def epoch(value):
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return stamp.timestamp() if stamp.tzinfo else None
    except (AttributeError, TypeError, ValueError, OverflowError):
        return None


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate observation key")
        result[key] = value
    return result


def load_json(path, maximum=2_000_000):
    if path.is_symlink() or path.stat().st_size > maximum:
        raise ValueError("Invalid observation file")
    with path.open("rb") as stream:
        raw = stream.read(maximum + 1)
    if len(raw) > maximum:
        raise ValueError("Invalid observation file")
    value = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_object)
    if not isinstance(value, dict):
        raise ValueError("Observation object required")
    return value


def check(name, kind, status, observed_at, reason, source, scope, **extra):
    return {
        "check_id": name,
        "kind": kind,
        "status": status,
        "observed_at": observed_at,
        "last_success_at": observed_at if status == "PASS" else None,
        "reason": reason,
        "source": source,
        "scope": scope,
        **extra,
    }


PROGRESS_VALIDATION = "TWO_SAME_CONTEXT_OBSERVATIONS_WITH_INCREASED_NONEMPTY_TEXT"
PROGRESS_WITNESS_SCHEMA = "orqevia.worker-progress-witness.v1"


def backend_progress_witnesses(data, identity, now, previous):
    """Compare content-free, same-context samples; an empty frame is not growth."""
    started = epoch(identity.get("started_at"))
    captured = epoch(data.get("observed_at"))
    revision = identity.get("source_revision")
    container_id = identity.get("container_id")
    if not (
        data.get("database_read") is True
        and isinstance(container_id, str)
        and re.fullmatch(r"[0-9a-f]{64}", container_id)
        and identity.get("process_state") == "running"
        and isinstance(revision, str)
        and re.fullmatch(r"[0-9a-f]{40}", revision)
        and data.get("runtime_revision") == revision
        and started is not None
        and captured is not None
        and started <= captured
        and -5 <= now - captured <= 120
    ):
        return []
    samples = data.get("worker_progress_samples")
    if not isinstance(samples, list) or len(samples) > 32:
        return []
    old = previous.get("progress_witnesses", []) if isinstance(previous, dict) else []
    old = old if isinstance(old, list) and len(old) <= 32 else []
    witnesses = []
    for sample in samples:
        if not isinstance(sample, dict):
            continue
        job_started = epoch(sample.get("started_at"))
        updated = epoch(sample.get("updated_at"))
        characters = sample.get("result_characters")
        keys = ("job_key_sha256", "lease_key_sha256", "result_sha256")
        if not (
            sample.get("validation") == "VALID_LOCAL_INFERENCING_CURRENT_LEASE"
            and all(isinstance(sample.get(key), str) and re.fullmatch(r"[0-9a-f]{64}", sample[key]) for key in keys)
            and type(characters) is int
            and 1 <= characters <= 128000
            and job_started is not None
            and updated is not None
            and started <= job_started < updated <= captured + 5
            and -5 <= now - updated <= 120
        ):
            continue
        binding = {
            "schema": PROGRESS_WITNESS_SCHEMA,
            "backend_container_id": container_id,
            "backend_source_revision": revision,
            "backend_started_at": identity["started_at"],
            "job_started_at": sample["started_at"],
            "job_key_sha256": sample["job_key_sha256"],
            "lease_key_sha256": sample["lease_key_sha256"],
        }
        witness = {
            **binding,
            "result_sha256": sample["result_sha256"],
            "result_characters": characters,
            "first_observed_at": data["observed_at"],
            "last_observed_at": data["observed_at"],
            "last_updated_at": sample["updated_at"],
            "last_genuine_progress_at": None,
            "progress_validation": None,
        }
        matching = [
            row for row in old if isinstance(row, dict) and all(row.get(key) == value for key, value in binding.items())
        ]
        if len(matching) == 1:
            prior = matching[0]
            first = epoch(prior.get("first_observed_at"))
            last = epoch(prior.get("last_observed_at"))
            prior_updated = epoch(prior.get("last_updated_at"))
            genuine = epoch(prior.get("last_genuine_progress_at"))
            prior_size = prior.get("result_characters")
            prior_digest = prior.get("result_sha256")
            valid_prior = (
                first is not None
                and last is not None
                and prior_updated is not None
                and job_started <= first <= last < captured
                and job_started < prior_updated <= last + 5
                and prior_updated <= updated
                and type(prior_size) is int
                and 1 <= prior_size <= 128000
                and isinstance(prior_digest, str)
                and re.fullmatch(r"[0-9a-f]{64}", prior_digest)
                and (
                    (prior.get("last_genuine_progress_at") is None and prior.get("progress_validation") is None)
                    or (
                        genuine is not None
                        and first <= genuine <= last
                        and prior.get("progress_validation") == PROGRESS_VALIDATION
                    )
                )
            )
            if valid_prior:
                unchanged = characters == prior_size and sample["result_sha256"] == prior_digest
                grew = characters > prior_size and sample["result_sha256"] != prior_digest and updated > prior_updated
                if unchanged or grew:
                    witness["first_observed_at"] = prior["first_observed_at"]
                    # A change happened after the previous read. Its timestamp
                    # alone can also reflect empty frames, so use that previous
                    # observation as a conservative lower bound on real growth.
                    witness["last_genuine_progress_at"] = (
                        prior["last_observed_at"] if grew else prior.get("last_genuine_progress_at")
                    )
                    witness["progress_validation"] = PROGRESS_VALIDATION if grew else prior.get("progress_validation")
        witnesses.append(witness)
    return witnesses


def native_worker_heartbeat_fresh(data, now, max_age_seconds=120):
    """A current tick from the native worker pool with a matching runtime revision."""
    heartbeat = data.get("worker_heartbeat") if isinstance(data, dict) else None
    if not isinstance(heartbeat, dict):
        return False
    tick = heartbeat.get("tick_epoch")
    if type(tick) not in (int, float) or not math.isfinite(tick):
        return False
    revision = data.get("runtime_revision")
    if not isinstance(revision, str) or not revision or heartbeat.get("source_revision") != revision:
        return False
    return -5 <= now - tick <= max_age_seconds


def backend_readiness_check(data, identity, now, previous=None):
    """Recent admission/completion, independently witnessed output growth, or a
    current native worker heartbeat from the same runtime revision."""
    executions = [
        (epoch(value), value)
        for value in (data.get("worker_started_at"), data.get("worker_completed_at"))
        if epoch(value) is not None
    ]
    worker, observed_at = max(executions, default=(None, None))
    started = epoch(identity.get("started_at"))
    witnesses = backend_progress_witnesses(data, identity, now, previous or {})
    fresh_progress = [
        row
        for row in witnesses
        if epoch(row.get("last_genuine_progress_at")) is not None
        and -5 <= now - epoch(row["last_genuine_progress_at"]) <= 120
    ]
    progress = max(fresh_progress, key=lambda row: epoch(row["last_genuine_progress_at"]), default=None)
    if data.get("database_read") is False:
        status, reason = "FAIL", "BACKEND_PERSISTENCE_READ_FAILED"
    elif progress:
        status, reason = "PASS", "PERSISTENCE_AND_RECENT_EXECUTION_PROGRESS_OBSERVED"
        observed_at = progress["last_genuine_progress_at"]
    elif worker is not None and started is not None and worker >= started and -5 <= now - worker <= 120:
        status, reason = "PASS", "PERSISTENCE_AND_RECENT_EXECUTION_OBSERVED"
    elif native_worker_heartbeat_fresh(data, now):
        status, reason = "PASS", "PERSISTENCE_AND_NATIVE_WORKER_HEARTBEAT_OBSERVED"
        observed_at = iso(data["worker_heartbeat"]["tick_epoch"])
    else:
        status = "UNKNOWN"
        reason = (
            "WORKER_EXECUTION_PROGRESS_STALE"
            if any(row["last_genuine_progress_at"] for row in witnesses)
            else "WORKER_EXECUTION_PROGRESS_NOT_CONFIRMED"
            if witnesses
            else "NATIVE_WORKER_HEARTBEAT_STALE_OR_MISMATCHED"
            if isinstance(data.get("worker_heartbeat"), dict)
            else "WORKER_HEARTBEAT_NOT_EXPOSED"
        )
    heartbeat = data.get("worker_heartbeat") if isinstance(data, dict) else None
    if isinstance(heartbeat, dict):
        tick = heartbeat.get("tick_epoch")
        heartbeat_at = iso(tick) if type(tick) in (int, float) else None
    else:
        heartbeat_at = None
    return check(
        "backend-readiness",
        "DEPENDENCY",
        status,
        observed_at if status == "PASS" else data.get("observed_at", iso(now)),
        reason,
        "sqlite-select-only:backend",
        "PERSISTENCE_AND_NATIVE_WORKER_HEARTBEAT"
        if reason == "PERSISTENCE_AND_NATIVE_WORKER_HEARTBEAT_OBSERVED"
        else "PERSISTENCE_AND_RECENT_WORKER_EXECUTION",
        database_read_observed_at=data.get("observed_at"),
        worker_started_at=data.get("worker_started_at"),
        worker_completed_at=data.get("worker_completed_at"),
        worker_progress_at=progress["last_genuine_progress_at"] if progress else None,
        worker_progress_started_at=progress["job_started_at"] if progress else None,
        worker_progress_validation=PROGRESS_VALIDATION if progress else None,
        worker_heartbeat_at=heartbeat_at,
        worker_heartbeat_sequence=heartbeat.get("tick_sequence") if isinstance(heartbeat, dict) else None,
        worker_heartbeat_state=heartbeat.get("state") if isinstance(heartbeat, dict) else None,
        progress_witnesses=witnesses,
    )


class Budget:
    def __init__(self, seconds=22):
        self.deadline = time.monotonic() + seconds

    def remaining(self, maximum):
        remaining = min(maximum, self.deadline - time.monotonic())
        if remaining <= 0:
            raise TimeoutError("Collection budget exhausted")
        return remaining


class Runner:
    def __init__(self, budget):
        self.budget = budget

    def run(self, args, *, script=None, timeout=3):
        result = subprocess.run(
            args,
            input=script,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=self.budget.remaining(timeout),
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        # Log exporter output uses stderr; never emit either raw stream.
        output = result.stdout + (result.stderr if "logs" in args else "")
        if len(output.encode("utf-8")) > 131072:
            raise ValueError("Observation output too large")
        return result.returncode, output


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # Functional checks must observe the fixed requested endpoint.


def https_read(path, context, timeout, *, read_body=True):
    if not path.startswith("/") or path.startswith("//"):
        raise ValueError("Fixed HTTPS path required")
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), NoRedirect(), urllib.request.HTTPSHandler(context=context)
    )
    with opener.open(ORIGIN + path, timeout=timeout) as response:
        if not read_body:
            return response.status, b""
        body = response.read(131073)
        if len(body) > 131072:
            raise ValueError("Observation response too large")
        return response.status, body


def https_url_get(url, context, timeout, *, read_body=True):
    """Verified HTTPS GET for a fixed absolute URL; no redirects are followed."""
    if not url.startswith("https://") or "://" in url[len("https://") :] or "?" in url or "#" in url:
        raise ValueError("Fixed HTTPS URL required")
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), NoRedirect(), urllib.request.HTTPSHandler(context=context)
    )
    with opener.open(url, timeout=timeout) as response:
        headers = {key.lower(): value for key, value in response.headers.items()}
        if not read_body:
            return response.status, headers, b""
        body = response.read(131073)
        if len(body) > 131072:
            raise ValueError("Observation response too large")
        return response.status, headers, body


def tls_check(name, path, context, budget, *, intelligence=False, reader=https_read):
    try:
        status, raw = reader(path, context, budget.remaining(3))
        if intelligence:
            body = json.loads(raw)
            passed = (
                status == 200
                and body.get("ok") is True
                and type(body.get("observation_count")) is int
                and body["observation_count"] >= 0
            )
        else:
            passed = status == 200 and b"ORQEVIA" in raw
        return check(
            name,
            "HTTPS_READINESS",
            "PASS" if passed else "FAIL",
            iso(time.time()),
            "HTTPS_READINESS_PASSED" if passed else "HTTPS_RESPONSE_INVALID",
            ORIGIN + path,
            "INTELLIGENCE_DATABASE_READ" if intelligence else "HTTPS_STATIC_ENTRYPOINT",
            certificate_verified=True,
        )
    except TimeoutError:
        status, reason = "UNKNOWN", "COLLECTION_BUDGET_OR_TIMEOUT"
    except urllib.error.HTTPError as error:
        if intelligence and error.code == 401:
            # The protected HTTPS route is supposed to reject this cookie-free
            # sampler. Its authenticated database health is independently
            # required by the service's fresh Docker healthcheck.
            return check(
                name,
                "HTTPS_READINESS",
                "PASS",
                iso(time.time()),
                "HTTPS_AUTH_BOUNDARY_ENFORCED",
                ORIGIN + path,
                "PROTECTED_HTTPS_AUTH_BOUNDARY_ONLY",
                certificate_verified=True,
                http_status=401,
            )
        status, reason = "FAIL", "HTTPS_HTTP_ERROR"
    except (urllib.error.URLError, ssl.SSLError, OSError):
        status, reason = "FAIL", "HTTPS_VERIFIED_CONNECTION_FAILED"
    except (ValueError, TypeError):
        status, reason = "FAIL", "HTTPS_RESPONSE_INVALID"
    return check(
        name,
        "HTTPS_READINESS",
        status,
        iso(time.time()),
        reason,
        ORIGIN + path,
        "HTTPS_FUNCTIONAL_ENDPOINT",
        certificate_verified=False,
    )


def gateway_https_check(context, budget, *, reader=https_url_get):
    """Verified HTTPS functional probe of the integration gateway's own health."""
    try:
        status, headers, raw = reader(GATEWAY_HTTPS_URL, context, budget.remaining(3))
        passed = status == 200 and raw == b"ok" and headers.get("x-orqevia-health-scope") == "GATEWAY_ONLY"
        return check(
            "gateway-https",
            "HTTPS_READINESS",
            "PASS" if passed else "FAIL",
            iso(time.time()),
            "GATEWAY_VERIFIED_HTTPS_HEALTH_PASSED" if passed else "GATEWAY_HTTPS_RESPONSE_INVALID",
            GATEWAY_HTTPS_URL,
            "GATEWAY_VERIFIED_HTTPS_HEALTH",
            certificate_verified=True,
            http_status=status,
        )
    except TimeoutError:
        status, reason = "UNKNOWN", "COLLECTION_BUDGET_OR_TIMEOUT"
    except urllib.error.HTTPError as exc:
        status, reason = "FAIL", "GATEWAY_HTTPS_HTTP_ERROR_" + str(exc.code)
    except (urllib.error.URLError, ssl.SSLError, OSError):
        status, reason = "FAIL", "HTTPS_VERIFIED_CONNECTION_FAILED"
    except (ValueError, TypeError):
        status, reason = "FAIL", "HTTPS_RESPONSE_INVALID"
    return check(
        "gateway-https",
        "HTTPS_READINESS",
        status,
        iso(time.time()),
        reason,
        GATEWAY_HTTPS_URL,
        "GATEWAY_VERIFIED_HTTPS_HEALTH",
        certificate_verified=False,
    )


def tunnel_https_check(service_id, url, context, budget, *, reader=https_url_get):
    """Verified public HTTPS journey for one connector's routed hostname."""
    try:
        try:
            status, headers, _ = reader(url, context, budget.remaining(3), read_body=False)
        except urllib.error.HTTPError as exc:
            status, headers = exc.code, {key.lower(): value for key, value in exc.headers.items()}
        edge = "cloudflare" in str(headers.get("server", "")).lower() or bool(headers.get("cf-ray"))
        passed = status in CLOUDFLARE_EDGE_STATUSES and edge
        return check(
            "tunnel-https",
            "HTTPS_READINESS",
            "PASS" if passed else "FAIL",
            iso(time.time()),
            "CLOUDFLARE_EDGE_HTTPS_JOURNEY_OBSERVED" if passed else "CLOUDFLARE_EDGE_RESPONSE_UNRECOGNIZED",
            url,
            "PUBLIC_CLOUDFLARE_EDGE_HTTPS_JOURNEY_" + service_id.upper(),
            certificate_verified=True,
            http_status=status,
        )
    except TimeoutError:
        status, reason = "UNKNOWN", "COLLECTION_BUDGET_OR_TIMEOUT"
    except (urllib.error.URLError, ssl.SSLError, OSError):
        status, reason = "FAIL", "HTTPS_VERIFIED_CONNECTION_FAILED"
    except (ValueError, TypeError):
        status, reason = "FAIL", "HTTPS_RESPONSE_INVALID"
    return check(
        "tunnel-https",
        "HTTPS_READINESS",
        status,
        iso(time.time()),
        reason,
        url,
        "PUBLIC_CLOUDFLARE_EDGE_HTTPS_JOURNEY_" + service_id.upper(),
        certificate_verified=False,
    )


def tunnel_connection_check(service_id, name, runner, budget, now, *, backend_id=None, connector_id=None):
    """Current ready tunnel connections from the connector's own readiness endpoint."""
    script = "NAME=" + repr(name) + "\n" + TUNNEL_READY_READ
    data = {}
    try:
        if not backend_id or not connector_id:
            raise ValueError("Backend or connector identity unavailable")
        code, raw = runner.run(
            [DOCKER, "exec", "-i", backend_id, "python", "-B", "-"],
            script=script,
            timeout=3,
        )
        if code == 0:
            data = json.loads(raw)
    except (OSError, ValueError, TimeoutError, subprocess.TimeoutExpired):
        pass
    if data.get("ready") is True:
        status, reason = "PASS", "CURRENT_READY_TUNNEL_CONNECTIONS_OBSERVED"
    elif data:
        status, reason = "FAIL", "NO_READY_TUNNEL_CONNECTIONS"
    else:
        status, reason = "UNKNOWN", "TUNNEL_READINESS_UNAVAILABLE"
    return check(
        "tunnel-connection",
        "DEPENDENCY",
        status,
        iso(now),
        reason,
        "cloudflared-ready:" + name + ":2000",
        "CONNECTOR_OWN_READY_ENDPOINT",
        ready_connections=data.get("ready_connections"),
        connector_id=data.get("connector_id"),
    )


def otel_check(metadata, text, now):
    backend = metadata.get(SERVICES["backend"][0], {})
    collector = metadata.get(SERVICES["otel-collector"][0], {})
    # Current production uses an independent collector on the backend's
    # network. Retain support for a genuinely shared legacy namespace without
    # treating that retired layout as the only valid transport.
    network = collector.get("network_mode")
    network_matches = bool(backend.get("container_id")) and (
        network == "container:" + backend["container_id"]
        or (network not in {None, "", "none"} and network == backend.get("network_mode"))
    )
    starts = [epoch(item.get("started_at")) for item in (backend, collector)]
    starts_known = all(stamp is not None for stamp in starts)
    stamps = []
    for line in text.splitlines():
        stamp = epoch(line.split(" ", 1)[0])
        if (
            stamp is not None
            and re.search(r'"otelcol.signal":\s*"(?:metrics|traces)"', line)
            and re.search(r'"(?:data points|spans)":\s*[1-9][0-9]*', line)
            and starts_known
            and all(stamp >= start for start in starts)
        ):
            stamps.append(stamp)
    stamp = max(stamps) if stamps else None
    if not backend.get("container_id") or not collector.get("container_id") or not collector.get("network_mode"):
        status, reason = "UNKNOWN", "OTEL_NAMESPACE_OBSERVATION_UNAVAILABLE"
    elif not network_matches:
        status, reason = "FAIL", "OTEL_BACKEND_NETWORK_MISMATCH"
    elif not starts_known:
        status, reason = "UNKNOWN", "OTEL_CONTAINER_START_OBSERVATION_UNAVAILABLE"
    elif stamp is None:
        status, reason = "UNKNOWN", "OTEL_EXPORT_OBSERVATION_UNAVAILABLE"
    elif not -5 <= now - stamp <= 120:
        status, reason = "UNKNOWN", "OTEL_EXPORT_OBSERVATION_STALE"
    else:
        status, reason = "PASS", "RECENT_EXPORT_ON_CURRENT_BACKEND_NETWORK"
    return check(
        "otel-export",
        "TELEMETRY",
        status,
        iso(stamp) if stamp is not None else iso(now),
        reason,
        "docker-logs:otel-collector",
        "RECENT_COLLECTOR_EXPORT_ON_BACKEND_NETWORK",
    )


def inspect_metadata(raw):
    """Retain unambiguous whitelisted observations only.

    Repeated names or shared container IDs cannot establish service identity.
    Reject all affected rows, irrespective of input order.
    """
    expected = {spec[0] for spec in SERVICES.values()}
    result = {}
    seen_names = set()
    ambiguous = set()
    ids = {}
    for line in raw.splitlines():
        try:
            row = json.loads(line)
            name = row.get("name", "").lstrip("/")
            if name not in expected:
                continue
            if name in seen_names:
                ambiguous.add(name)
            seen_names.add(name)
            container_id = row.get("container_id")
            if not isinstance(container_id, str) or not container_id:
                ambiguous.add(name)
                continue
            ids.setdefault(container_id, set()).add(name)
            observations = row.get("health_observations", [])
            if not isinstance(observations, list) or any(not isinstance(item, dict) for item in observations):
                ambiguous.add(name)
                continue
            result[name] = row
        except (ValueError, AttributeError, TypeError):
            continue
    for names in ids.values():
        if len(names) > 1:
            ambiguous.update(names)
    return {name: row for name, row in result.items() if name not in ambiguous}


def history_for(canary, previous, archive_root):
    """Preserve original failure/success dates from at most 48 bounded archives."""
    histories = previous.get("canary_check_history", {})
    histories = (
        {key: dict(value) for key, value in histories.items() if isinstance(value, dict)}
        if isinstance(histories, dict)
        else {}
    )
    records = []
    total = 0
    try:
        paths = sorted(archive_root.glob("FULL-STACK-CANARY-*.json"))[-48:]
        # Admit newest archives first, then replay in chronological order.
        # Charge each read's exact upper bound, including its overflow byte.
        for path in reversed(paths):
            try:
                size = path.stat().st_size
                if size > 131072 or total + size + 1 > 2_000_000:
                    continue
                total += size + 1
                records.append(load_json(path, size))
            except (OSError, ValueError):
                continue
    except (OSError, ValueError):
        pass
    records.reverse()
    records.append(canary)
    for record in records:
        if record.get("schema_version") != "orqevia.full-stack-canary.v1":
            continue
        rows = bounded_rows(record.get("checks"), 128)
        names = {}
        for row in rows:
            name = row.get("name")
            if isinstance(name, str):
                names[name] = names.get(name, 0) + 1
        for row in rows:
            name = row.get("name")
            if not isinstance(name, str) or names.get(name) != 1:
                continue
            stamp = epoch(row.get("observed_at"))
            if stamp is None:
                continue
            item = histories.setdefault(row["name"], {})
            last = epoch(item.get("last_success_at"))
            first = epoch(item.get("first_failure_at"))
            if row.get("status") == "PASS" and (last is None or stamp > last):
                item["last_success_at"] = row["observed_at"]
                if first is not None and stamp >= first:
                    item.pop("first_failure_at", None)
            elif row.get("status") == "FAIL" and (last is None or stamp > last) and (first is None or stamp < first):
                item["first_failure_at"] = row["observed_at"]
    return histories


def bounded_rows(value, maximum):
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) and len(value) <= maximum else []


def merge_check_history(result, previous):
    prior = {row.get("service_id"): row for row in bounded_rows(previous.get("services"), 32)}
    for service in result["services"]:
        old = {row.get("check_id"): row for row in bounded_rows(prior.get(service["service_id"], {}).get("checks"), 16)}
        for row in service["checks"]:
            previous_row = old.get(row["check_id"], {})
            if row["status"] != "PASS":
                row["last_success_at"] = previous_row.get("last_success_at")
                if previous_row.get("first_failure_at"):
                    row["first_failure_at"] = previous_row["first_failure_at"]
                elif row["status"] == "FAIL":
                    row["first_failure_at"] = row["observed_at"]


def collect(
    context,
    *,
    runner,
    budget,
    now=None,
    previous=None,
    canary=None,
    archive_root=CANARY_ROOT / "full-stack-canary-history",
    reader=https_read,
    url_reader=https_url_get,
    tls_context=None,
    public_tls_context=None,
):
    now = time.time() if now is None else now
    previous = previous or {}
    native = context.get("native_identity", {})
    host = context.get("host_receipt", {})
    identity = host.get("host_id") == native.get("host_id") and bool(native.get("host_id"))
    boot = epoch(host.get("boot_id")) == epoch(native.get("boot_id")) and epoch(native.get("boot_id")) is not None
    host_stamp = host.get("captured_at")
    host_stamp = host_stamp if type(host_stamp) in (int, float) and math.isfinite(host_stamp) else None
    host_fresh = (
        host_stamp is not None
        and -5 <= now - host_stamp <= 120
        and host.get("schema") == "orqevia.host-metrics.v1"
        and host.get("collector_id") == "abex-host-metrics-v1"
        and host.get("cadence_seconds") == 60
    )
    source = context.get("integrity", {})
    collector_checks = [
        check(
            "collector-source",
            "CONFIGURATION",
            "PASS" if source.get("status") == "PASS" else "FAIL",
            source.get("observed_at", iso(now)),
            source.get("reason", "SOURCE_INTEGRITY_UNAVAILABLE"),
            "installed-file-sha256-and-dacl",
            "FIXED_HOST_COLLECTOR_SOURCE",
        ),
        check(
            "host-identity",
            "CONFIGURATION",
            "PASS" if identity and host_fresh else "UNKNOWN",
            iso(host_stamp) if host_stamp is not None else iso(now),
            "HOST_IDENTITY_MATCHED" if identity and host_fresh else "HOST_RECEIPT_IDENTITY_OR_FRESHNESS_UNAVAILABLE",
            "native-host-and-host-receipt",
            "NATIVE_SAME_HOST",
        ),
        check(
            "boot-identity",
            "CONFIGURATION",
            "PASS" if boot and host_fresh else "UNKNOWN",
            iso(host_stamp) if host_stamp is not None else iso(now),
            "BOOT_IDENTITY_MATCHED" if boot and host_fresh else "HOST_RECEIPT_SAME_BOOT_UNAVAILABLE",
            "native-boot-and-host-receipt",
            "NATIVE_SAME_BOOT",
        ),
    ]
    metadata = {}
    try:
        _, raw = runner.run(
            [DOCKER, "inspect", "--format", INSPECT_FORMAT, *(spec[0] for spec in SERVICES.values())], timeout=4
        )
        metadata = inspect_metadata(raw)
    except (OSError, ValueError, KeyError, TimeoutError, subprocess.TimeoutExpired):
        pass
    services = []
    for service_id, (name, required) in SERVICES.items():
        item = metadata.get(name, {})
        observations = item.get("health_observations", [])
        successes = [row.get("observed_at") for row in observations if row.get("exit_code") == 0]
        services.append(
            {
                "service_id": service_id,
                "container_name": name,
                "observed_at": iso(time.time()),
                "process_state": item.get("process_state", "UNKNOWN"),
                "docker_health": item.get("docker_health"),
                "health_observed_at": observations[-1].get("observed_at") if observations else None,
                "health_last_success_at": successes[-1] if successes else None,
                "checks": [
                    check(
                        key,
                        kind,
                        "NOT_CONFIGURED",
                        None,
                        "VERIFIED_FUNCTIONAL_PROBE_NOT_CONFIGURED",
                        "host-operational-collector",
                        "DECLARED_SERVICE_CHECK",
                    )
                    for key, kind in required.items()
                ],
            }
        )
    by_id = {row["service_id"]: row for row in services}

    def set_check(service_id, item):
        rows = by_id[service_id]["checks"]
        rows[next(index for index, row in enumerate(rows) if row["check_id"] == item["check_id"])] = item

    def target_id(service_id):
        container_id = metadata.get(SERVICES[service_id][0], {}).get("container_id")
        if not isinstance(container_id, str) or not container_id:
            raise ValueError("Container identity unavailable")
        return container_id

    backend = by_id["backend"]
    set_check(
        "backend",
        check(
            "backend-health",
            "DOCKER_HEALTHCHECK",
            "PASS"
            if backend["docker_health"] == "healthy"
            else "FAIL"
            if backend["docker_health"] == "unhealthy"
            else "UNKNOWN",
            backend["health_observed_at"],
            "CONFIGURATION_LIVENESS_ONLY",
            "docker-healthcheck:backend",
            "CONFIGURATION_LIVENESS",
        ),
    )
    backend_data = {}
    try:
        backend_identity = metadata.get(SERVICES["backend"][0], {})
        container_id = target_id("backend")
        code, raw = runner.run([DOCKER, "exec", "-i", container_id, "python", "-B", "-"], script=BACKEND_READ)
        backend_data = json.loads(raw) if code == 0 else {}
        old_backend = next(
            (row for row in bounded_rows(previous.get("services"), 32) if row.get("service_id") == "backend"), {}
        )
        old_check = next(
            (row for row in bounded_rows(old_backend.get("checks"), 16) if row.get("check_id") == "backend-readiness"),
            {},
        )
        set_check("backend", backend_readiness_check(backend_data, backend_identity, time.time(), previous=old_check))
    except (OSError, ValueError, TimeoutError, subprocess.TimeoutExpired):
        set_check(
            "backend",
            check(
                "backend-readiness",
                "DEPENDENCY",
                "UNKNOWN",
                iso(time.time()),
                "BACKEND_OBSERVATION_UNAVAILABLE",
                "sqlite-select-only:backend",
                "PERSISTENCE_AND_RECENT_WORKER_EXECUTION",
            ),
        )
    try:
        code, raw = runner.run([DOCKER, "exec", target_id("ollama"), "ollama", "list"])
        required = backend_data.get("required_models", [])
        installed = {line.split()[0] for line in raw.splitlines()[1:] if line.split()}
        status = (
            "PASS"
            if code == 0 and required and set(required) <= installed
            else "FAIL"
            if code == 0 and required
            else "UNKNOWN"
        )
        set_check(
            "ollama",
            check(
                "model-inventory",
                "DEPENDENCY",
                status,
                iso(time.time()),
                "REQUIRED_MODEL_INVENTORY_PRESENT"
                if status == "PASS"
                else "REQUIRED_MODEL_INVENTORY_UNAVAILABLE_OR_MISSING",
                "ollama-list:existing-runtime",
                "INSTALLED_MODELS_ONLY_NO_INFERENCE",
            ),
        )
    except (OSError, ValueError, TimeoutError, subprocess.TimeoutExpired):
        set_check(
            "ollama",
            check(
                "model-inventory",
                "DEPENDENCY",
                "UNKNOWN",
                iso(time.time()),
                "MODEL_INVENTORY_UNAVAILABLE",
                "ollama-list:existing-runtime",
                "INSTALLED_MODELS_ONLY_NO_INFERENCE",
            ),
        )
    try:
        code, raw = runner.run(
            [DOCKER, "exec", "-i", target_id("coaching"), "python", "-B", "-"], script=COACHING_READ
        )
        row = json.loads(raw) if code == 0 else {}
        tick = row.get("tick_epoch")
        revision = metadata.get(SERVICES["coaching"][0], {}).get("source_revision")
        passed = (
            type(tick) in (int, float)
            and -5 <= time.time() - tick <= 60
            and bool(revision)
            and row.get("source_revision") == revision
        )
        set_check(
            "coaching",
            check(
                "controller-heartbeat",
                "DEPENDENCY",
                "PASS" if passed else "UNKNOWN",
                iso(tick) if type(tick) in (int, float) else iso(time.time()),
                "CURRENT_CONTROLLER_TICK" if passed else "CONTROLLER_TICK_OR_SOURCE_UNAVAILABLE",
                "sqlite-select-only:coaching-controller",
                "CONTROLLER_HEARTBEAT_ONLY",
            ),
        )
    except (OSError, ValueError, TimeoutError, subprocess.TimeoutExpired):
        set_check(
            "coaching",
            check(
                "controller-heartbeat",
                "DEPENDENCY",
                "UNKNOWN",
                iso(time.time()),
                "CONTROLLER_OBSERVATION_UNAVAILABLE",
                "sqlite-select-only:coaching-controller",
                "CONTROLLER_HEARTBEAT_ONLY",
            ),
        )
    try:
        _, raw = runner.run([DOCKER, "logs", "--timestamps", "--tail", "96", target_id("otel-collector")], timeout=2)
        set_check("otel-collector", otel_check(metadata, raw, time.time()))
    except (OSError, ValueError, TimeoutError, subprocess.TimeoutExpired):
        set_check("otel-collector", otel_check(metadata, "", time.time()))
    for service_id, name, path, intelligence in (
        ("interface", "interface-https", "/pwa/", False),
        ("intelligence", "intelligence-https", "/api/orqevia/intelligence/health", True),
    ):
        set_check(service_id, tls_check(name, path, tls_context, budget, intelligence=intelligence, reader=reader))
    set_check(
        "integration-gateway",
        gateway_https_check(tls_context, budget, reader=url_reader),
    )
    for service_id in ("cloudflared", "cloudflared-dual"):
        set_check(
            service_id,
            tunnel_connection_check(
                service_id, SERVICES[service_id][0], runner, budget, now,
                backend_id=metadata.get(SERVICES["backend"][0], {}).get("container_id"),
                connector_id=metadata.get(SERVICES[service_id][0], {}).get("container_id"),
            ),
        )
        set_check(
            service_id,
            tunnel_https_check(
                service_id, TUNNEL_PUBLIC_ROUTES[service_id], public_tls_context, budget, reader=url_reader
            ),
        )
    result = {
        "schema_version": "orqevia.operational-observation.v1",
        "host_id": native.get("host_id"),
        "boot_id": native.get("boot_id"),
        "observed_at": iso(time.time()),
        "cadence_seconds": 60,
        "services": services,
        "collector_checks": collector_checks,
        "canary": canary or {},
        "canary_check_history": history_for(canary or {}, previous, archive_root),
        "limits": [
            "NO_GENERATION_CALLS",
            "NO_NEW_PRIVATE_HTTP_PROBES",
            "GATEWAY_HTTPS_IS_PUBLISHED_LOOPBACK_HEALTH",
            "TUNNEL_HTTPS_IS_CLOUDFLARE_EDGE_JOURNEY_NOT_ORIGIN_APP_ACCEPTANCE",
            "TUNNEL_CONNECTION_IS_CONNECTOR_OWN_READY_ENDPOINT",
            "NATIVE_WORKER_HEARTBEAT_IS_LIVENESS_NOT_EXECUTION_PROOF",
        ],
    }
    merge_check_history(result, previous)
    return result


def atomic_write(path, value):
    raw = json.dumps(value, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
    if len(raw) > 2_000_000:
        raise ValueError("Receipt too large")
    descriptor, temporary = tempfile.mkstemp(prefix=".operational-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main():
    if len(sys.argv) != 1 or Path(__file__).resolve().parent != ROOT.resolve():
        raise SystemExit("Fixed installed collector required")
    context = json.loads(sys.stdin.read(131073))
    output = ROOT / "receipt" / "operational-health.json"
    previous, canary = {}, {}
    for path, target in ((output, "previous"), (CANARY_ROOT / "LATEST-FULL-STACK-CANARY.json", "canary")):
        try:
            value = load_json(path)
            if target == "previous":
                previous = value
            else:
                canary = value
        except (OSError, ValueError):
            pass
    ca = ROOT / "orqevia-ca.crt"
    tls_context = ssl.create_default_context(cafile=str(ca) if context.get("ca_verified") is True else None)
    public_tls_context = ssl.create_default_context()
    budget = Budget()
    result = collect(
        context,
        runner=Runner(budget),
        budget=budget,
        previous=previous,
        canary=canary,
        tls_context=tls_context,
        public_tls_context=public_tls_context,
    )
    atomic_write(output, result)
    refreshed = False
    try:
        status, _ = https_read("/interface/v1/telemetry", tls_context, 3, read_body=False)
        refreshed = status == 200
    except (OSError, ValueError, urllib.error.URLError):
        pass
    print(
        json.dumps(
            {
                "schema_version": result["schema_version"],
                "observed_at": result["observed_at"],
                "service_count": len(result["services"]),
                "https_refresh_succeeded": refreshed,
            }
        )
    )


if __name__ == "__main__":
    main()
