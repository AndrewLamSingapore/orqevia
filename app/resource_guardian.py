"""Optional resource admission in the existing coordinator, without a new daemon.

An Owner mode is a resource preference, never permission to resume background
inference, select a provider, send source off host, or increase spending.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import time
import uuid

MODES = {"Eco", "Balanced", "Performance", "Mission", "Recovery", "HOME_ECO", "ULTRA_ECO"}
SCHEMA = "abex.resource-profile.v1"


def number(value, *, minimum=0, maximum=math.inf):
    if type(value) not in (int, float) or not math.isfinite(value) or not minimum <= value <= maximum:
        raise ValueError("Finite measured resource value required")
    return value


@dataclass(frozen=True)
class Workload:
    lane: str
    peak_memory_bytes: int
    cpu_threads: int = 1
    priority: int = 50
    gpu_memory_bytes: int = 0
    inference: bool = False
    model: str | None = None

    def __post_init__(self):
        if self.lane not in {"inference", "tools", "build"}:
            raise ValueError("Unknown resource lane")
        for value in (self.peak_memory_bytes, self.gpu_memory_bytes):
            if type(value) is not int or value < 0:
                raise ValueError("Nonnegative explicit memory estimate required")
        if self.peak_memory_bytes == 0:
            raise ValueError("Positive memory budget required")
        if type(self.cpu_threads) is not int or self.cpu_threads < 1:
            raise ValueError("Positive CPU thread estimate required")
        if type(self.priority) is not int or not 0 <= self.priority <= 100:
            raise ValueError("Invalid workload priority")


@dataclass(frozen=True)
class Observation:
    captured_at: float
    host_available_bytes: int | None
    cpu_percent: float | None
    runtime_available_bytes: int | None = None
    disk_available_bytes: int | None = None
    gpu_available_bytes: int | None = None
    temperature_c: float | None = None
    host_boot_id: str | None = None
    commit_available_bytes: int | None = None
    disk_busy_percent: float | None = None
    resident_model: str | None = None
    resident_credit_bytes: int = 0
    runtime_identity_valid: bool | None = None
    runtime_host_resident_bytes: int | None = None
    cpu_source: str | None = None


@dataclass(frozen=True)
class Decision:
    admitted: bool
    selected_mode: str
    effective_mode: str
    reason: str
    concurrency: int
    recovering: bool
    unknown_metrics: tuple[str, ...] = ()


class Profile:
    def __init__(self, data):
        if not isinstance(data, dict) or data.get("schema") != SCHEMA:
            raise ValueError("Unsupported resource profile")
        if data.get("mode") not in MODES or not data.get("evidence"):
            raise ValueError("Explicit mode and measurement evidence required")
        if "host_system" in data:
            from .host_metrics import PORTABLE_SYSTEMS

            if (data["host_system"] not in PORTABLE_SYSTEMS
                    or not isinstance(data.get("host_id"), str) or not data["host_id"].strip()
                    or not isinstance(data.get("host_metrics_path"), str)
                    or not Path(data["host_metrics_path"]).is_absolute()):
                raise ValueError("Portable profile requires a native system, host identity and absolute receipt path")
        self.data = data
        hardware = data["hardware"]
        for key in ("logical_processors", "host_memory_bytes", "runtime_memory_bytes", "disk_bytes"):
            if type(hardware[key]) is not int or hardware[key] < 1:
                raise ValueError("Observed hardware envelope required")
        for key in ("host_memory", "runtime_memory", "disk"):
            number(data["reserve_fractions"][key], minimum=0.01, maximum=0.8)
        thresholds = data["thresholds"]
        number(thresholds["cpu_busy_percent"], minimum=1, maximum=100)
        number(thresholds["cpu_recovery_percent"], minimum=1, maximum=100)
        if thresholds["cpu_recovery_percent"] >= thresholds["cpu_busy_percent"]:
            raise ValueError("Distinct pressure and recovery thresholds required")
        number(thresholds.get("memory_recovery_multiplier", 1.2), minimum=1, maximum=2)
        if thresholds.get("temperature_c") is not None:
            number(thresholds["temperature_c"], minimum=1, maximum=150)
        number(data["freshness_seconds"], minimum=1, maximum=600)
        for lane in ("inference", "tools", "build"):
            value = data["qualified_concurrency"][lane]
            if type(value) is not int or not 1 <= value <= hardware["logical_processors"]:
                raise ValueError("Qualified concurrency must fit observed CPU capacity")
        for model, value in data.get("model_memory_bytes", {}).items():
            if not isinstance(model, str) or not model or type(value) is not int or value < 1:
                raise ValueError("Explicit qualified model memory budget required")
        cpu_embedding = data.get("cpu_embedding")
        if cpu_embedding is not None:
            if (not isinstance(cpu_embedding, dict)
                    or set(cpu_embedding) != {"model_sha256", "bundle_sha256", "runtime_versions", "threads", "memory_bytes"}
                    or not isinstance(cpu_embedding["bundle_sha256"], str)
                    or not re.fullmatch(r"[0-9a-f]{64}", cpu_embedding["bundle_sha256"])
                    or not isinstance(cpu_embedding["runtime_versions"], dict)
                    or set(cpu_embedding["runtime_versions"]) != {"onnxruntime", "transformers", "tokenizers", "numpy"}
                    or any(not isinstance(v, str) or not 0 < len(v) <= 128 for v in cpu_embedding["runtime_versions"].values())
                    or not isinstance(cpu_embedding["model_sha256"], str)
                    or not re.fullmatch(r"[0-9a-f]{64}", cpu_embedding["model_sha256"])
                    or type(cpu_embedding["threads"]) is not int
                    or not 1 <= cpu_embedding["threads"] <= min(8, hardware["logical_processors"])
                    or type(cpu_embedding["memory_bytes"]) is not int
                    or not 0 < cpu_embedding["memory_bytes"] <= hardware["runtime_memory_bytes"]):
                raise ValueError("Explicit pinned CPU embedding envelope required")
        for model, value in data.get("model_digests", {}).items():
            if (
                model not in data.get("model_memory_bytes", {})
                or not isinstance(value, str)
                or not re.fullmatch(r"[0-9a-f]{64}", value)
            ):
                raise ValueError("Resident credit needs an exact qualified model digest")
        if data.get("resident_memory_path"):
            if type(data.get("qualified_context_tokens")) is not int or data["qualified_context_tokens"] < 1:
                raise ValueError("Resident credit needs a qualified context envelope")
            if type(data.get("resident_base_reserve_bytes")) is not int or data["resident_base_reserve_bytes"] < 1:
                raise ValueError("Resident credit needs a measured non-model process reserve")
        if data.get("require_runtime_identity"):
            if not isinstance(data.get("qualified_runtime_version"), str) or not data["qualified_runtime_version"]:
                raise ValueError("Runtime qualification needs a measured version")
            if set(data.get("model_digests", {})) != set(data.get("model_memory_bytes", {})):
                raise ValueError("Runtime qualification needs every budgeted model digest")
            for key in ("qualified_context_tokens", "qualified_output_tokens"):
                if type(data.get(key)) is not int or data[key] < 1:
                    raise ValueError("Runtime qualification needs the measured token envelope")
        if data.get("runtime_host_memory_ceiling_bytes") is not None:
            ceiling = data["runtime_host_memory_ceiling_bytes"]
            overhead = data.get("runtime_host_overhead_reserve_bytes")
            if type(ceiling) is not int or ceiling < hardware["runtime_memory_bytes"]:
                raise ValueError("Host accounting needs the verified VM ceiling")
            if type(overhead) is not int or overhead < 1:
                raise ValueError("Host accounting needs an explicit VM overhead reserve")
        # One heavy inference remains the qualified initial physical envelope.
        if data["qualified_concurrency"]["inference"] != 1:
            raise ValueError("Additional inference slots require a separately qualified implementation")
        for mode in MODES:
            row = data["modes"][mode]
            for lane in ("inference", "tools", "build"):
                if type(row[lane]) is not int or not 0 <= row[lane] <= data["qualified_concurrency"][lane]:
                    raise ValueError("Mode exceeds qualified concurrency")
        self.digest = hashlib.sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()

    @classmethod
    def read(cls, path):
        path = Path(path)
        if path.stat().st_size > 131072:
            raise ValueError("Resource profile is too large")
        return cls(json.loads(path.read_text(encoding="utf-8-sig")))

    def decide(
        self,
        observation,
        workload,
        *,
        mode=None,
        active=0,
        reserved_bytes=0,
        owner_paused=False,
        recovering=False,
        now=None,
    ):
        mode = mode or self.data["mode"]
        if mode not in MODES:
            raise ValueError("Unknown operating mode")
        current = time.time() if now is None else now
        capacity = self.data["hardware"]
        thresholds = self.data["thresholds"]
        unknown = tuple(
            name
            for name, value in (
                ("cpu", observation.cpu_percent),
                ("host_memory", observation.host_available_bytes),
                ("gpu_memory", observation.gpu_available_bytes),
                ("temperature", observation.temperature_c),
            )
            if value is None
        )
        limit = self.data["modes"][mode][workload.lane]

        def decision(allowed, reason, recovery=None):
            state = recovering if recovery is None else recovery
            return Decision(allowed, mode, "Recovery" if state else mode, reason, limit, state, unknown)

        if workload.inference and "host_system" in self.data:
            return decision(False, "PORTABLE_INFERENCE_UNQUALIFIED")
        if "host_system" in self.data and observation.disk_available_bytes is None:
            return decision(False, "PORTABLE_DISK_CAPACITY_UNKNOWN", True)
        if workload.inference and owner_paused and workload.priority < 50:
            return decision(False, "OWNER_BACKGROUND_PAUSED")
        if (
            workload.inference
            and workload.model is not None
            and self.data.get("require_runtime_identity")
            and observation.runtime_identity_valid is not True
        ):
            return decision(False, "MODEL_RUNTIME_QUALIFICATION_MISMATCH", True)
        try:
            age = current - number(observation.captured_at)
            if not 0 <= age <= self.data["freshness_seconds"]:
                return decision(False, "RESOURCE_OBSERVATION_STALE", True)
            if observation.host_available_bytes is None or observation.cpu_percent is None:
                return decision(False, "HOST_CAPACITY_UNKNOWN", True)
            number(observation.host_available_bytes, maximum=capacity["host_memory_bytes"])
            number(observation.cpu_percent, maximum=100)
            for value in (
                observation.runtime_available_bytes,
                observation.disk_available_bytes,
                observation.gpu_available_bytes,
                observation.temperature_c,
                observation.commit_available_bytes,
                observation.disk_busy_percent,
            ):
                if value is not None:
                    number(value)
        except (ValueError, TypeError):
            return decision(False, "RESOURCE_OBSERVATION_INVALID", True)
        host_reserve = math.ceil(capacity["host_memory_bytes"] * self.data["reserve_fractions"]["host_memory"])
        runtime_reserve = math.ceil(capacity["runtime_memory_bytes"] * self.data["reserve_fractions"]["runtime_memory"])
        # A measured peak is a total footprint, not another full allocation on
        # every request. Only this exact model's verified live working set can
        # offset its budget; explicit job RAM above that budget remains reserved.
        credit = 0
        if workload.inference and workload.model is not None and workload.model == observation.resident_model:
            if type(observation.resident_credit_bytes) is not int or observation.resident_credit_bytes < 0:
                return decision(False, "RESOURCE_OBSERVATION_INVALID", True)
            credit = min(
                observation.resident_credit_bytes, self.data.get("model_memory_bytes", {}).get(workload.model, 0)
            )
        workload_required = max(0, workload.peak_memory_bytes - credit)
        reserved = max(0, reserved_bytes)
        required = workload_required + reserved
        host_required = workload_required
        # Windows already charges resident WSL physical pages. Linux model
        # allocations can reuse them; their growth cannot exceed the verified
        # VM ceiling plus an explicit host overhead reserve. Keep the entire
        # workload budget against Linux headroom, and never credit native tools.
        resident = observation.runtime_host_resident_bytes
        ceiling = self.data.get("runtime_host_memory_ceiling_bytes")
        overhead = self.data.get("runtime_host_overhead_reserve_bytes", 0)
        if workload.inference and workload.model is not None and ceiling is not None:
            if type(resident) is int and 0 <= resident <= ceiling + overhead:
                host_required = min(workload_required, max(0, ceiling + overhead - resident))
                # MemAvailable includes reusable guest cache/free pages. Any
                # resident host pages above the guest's nonavailable memory
                # and overhead reserve are already charged reusable capacity.
                # Keep Linux's separate full-budget/reserve check below.
                available = observation.runtime_available_bytes
                if type(available) is int and 0 <= available <= capacity["runtime_memory_bytes"]:
                    used = capacity["runtime_memory_bytes"] - available
                    reusable = max(0, resident - used - overhead)
                    host_required = min(host_required, max(0, workload_required - reusable))
        # Guest reuse applies only to this qualified model, not other active
        # reservations whose physical placement has not been established.
        host_required += reserved
        if observation.host_available_bytes - host_required < host_reserve:
            return decision(False, "WAITING_FOR_HOST_MEMORY", True)
        if observation.commit_available_bytes is not None and host_required > observation.commit_available_bytes:
            return decision(False, "WAITING_FOR_COMMIT_CAPACITY", True)
        if workload.inference:
            if observation.runtime_available_bytes is None:
                return decision(False, "RUNTIME_MEMORY_UNKNOWN", True)
            if observation.runtime_available_bytes - required < runtime_reserve:
                return decision(False, "WAITING_FOR_RUNTIME_MEMORY", True)
        if observation.disk_available_bytes is not None:
            if observation.disk_available_bytes < capacity["disk_bytes"] * self.data["reserve_fractions"]["disk"]:
                return decision(False, "WAITING_FOR_DISK_CAPACITY", True)
        if observation.disk_busy_percent is not None and observation.disk_busy_percent >= thresholds.get(
            "disk_busy_percent", 100
        ):
            return decision(False, "WAITING_FOR_DISK_IO", True)
        if workload.gpu_memory_bytes:
            if observation.gpu_available_bytes is None:
                return decision(False, "GPU_CAPACITY_UNVERIFIED", True)
            if workload.gpu_memory_bytes > observation.gpu_available_bytes:
                return decision(False, "WAITING_FOR_GPU_MEMORY", True)
        thermal_limit = thresholds.get("temperature_c")
        if (
            thermal_limit is not None
            and observation.temperature_c is not None
            and observation.temperature_c >= thermal_limit
        ):
            return decision(False, "OBSERVED_THERMAL_PRESSURE", True)
        if observation.cpu_percent >= thresholds["cpu_busy_percent"]:
            return decision(False, "WAITING_FOR_CPU_CAPACITY", True)
        if recovering and observation.cpu_percent > thresholds["cpu_recovery_percent"]:
            return decision(False, "RECOVERY_HYSTERESIS", True)
        if recovering and observation.host_available_bytes < host_reserve * thresholds.get(
            "memory_recovery_multiplier", 1.2
        ):
            return decision(False, "RECOVERY_MEMORY_HYSTERESIS", True)
        recovering = False
        if mode == "Recovery" and workload.priority < 100:
            return decision(False, "RECOVERY_MODE_NONESSENTIAL_DEFERRED", True)
        if active >= limit:
            return decision(False, "QUALIFIED_LANE_CAPACITY")
        available_threads = max(1, math.floor(capacity["logical_processors"] * (100 - observation.cpu_percent) / 100))
        if workload.cpu_threads > available_threads:
            return decision(False, "WAITING_FOR_CPU_THREADS")
        return decision(True, "CAPACITY_AVAILABLE")


def capture(profile):
    """Read existing host telemetry plus immediate process/VM memory headroom."""
    data = profile.data
    if "host_system" in data:
        return capture_portable(profile)
    raw = Path(data["host_metrics_path"]).read_bytes()
    if len(raw) > 131072:
        raise ValueError("Oversized host receipt")
    host = json.loads(raw.decode("utf-8-sig"))
    if host.get("schema") != "orqevia.host-metrics.v1" or host.get("collector_id") != "abex-host-metrics-v1":
        raise ValueError("Unknown host receipt provenance")
    if data.get("host_id") and host.get("host_id") != data["host_id"]:
        raise ValueError("Host receipt identity mismatch")
    captured = host.get("captured_at", 0)
    from .host_metrics import SOURCES, _measurement

    now = time.time()
    cpu_field = host.get("field_status", {}).get("cpu_percent", {})
    cpu, _ = _measurement(
        host.get("cpu_percent"),
        raw=cpu_field,
        source=SOURCES["cpu"],
        stamp=cpu_field.get("captured_at", captured),
        receipt_stamp=captured,
        now=now,
        maximum=100,
    )
    cpu_source = SOURCES["cpu"] if cpu is not None else None
    native_cpu = host.get("resource_cpu", {})
    native_source = "Get-Counter/Processor(_Total).PercentProcessorTime"
    if (
        native_cpu.get("source") == native_source
        and host.get("boot_id")
        and native_cpu.get("boot_id") == host["boot_id"]
    ):
        native, _ = _measurement(
            native_cpu.get("percent"),
            raw=native_cpu,
            source=native_source,
            stamp=native_cpu.get("captured_at"),
            receipt_stamp=captured,
            now=now,
            maximum=100,
        )
        if native is not None:
            cpu, cpu_source = native, native_source
    memory = host.get("memory", {})
    available, _ = _measurement(
        memory.get("available_bytes"),
        raw=memory,
        source=SOURCES["memory"],
        stamp=memory.get("captured_at", captured),
        receipt_stamp=captured,
        now=now,
        integer=True,
    )
    disk = host.get("disk", {})
    disk_available, _ = _measurement(
        disk.get("available_bytes"),
        raw=disk,
        source=SOURCES["disk"],
        stamp=disk.get("captured_at", captured),
        receipt_stamp=captured,
        now=now,
        integer=True,
    )
    # The command adapter runs natively on Windows; psutil is an existing
    # project dependency. Linux uses the mounted host receipt unchanged.
    if os.name == "nt":
        import psutil

        available = psutil.virtual_memory().available
    runtime_available = None
    try:
        lines = Path("/proc/meminfo").read_text(encoding="ascii").splitlines()
        runtime_available = next(int(line.split()[1]) * 1024 for line in lines if line.startswith("MemAvailable:"))
    except (OSError, ValueError, StopIteration):
        pass
    resident_model, resident_bytes = capture_resident_credit(profile)
    runtime_host_resident = None
    runtime_host = host.get("wsl_runtime", {})
    if (
        runtime_host.get("source") == "Get-Process/vmmemWSL.WorkingSet64"
        and isinstance(host.get("boot_id"), str)
        and bool(host.get("boot_id"))
        and runtime_host.get("process_count") == 1
        and runtime_host.get("boot_id") == host.get("boot_id")
    ):
        runtime_host_resident, _ = _measurement(
            runtime_host.get("working_set_bytes"),
            raw=runtime_host,
            source="Get-Process/vmmemWSL.WorkingSet64",
            stamp=runtime_host.get("captured_at"),
            receipt_stamp=captured,
            now=now,
            integer=True,
        )
    return Observation(
        captured,
        available,
        cpu,
        runtime_available,
        disk_available,
        host.get("gpu", {}).get("available_bytes"),
        host.get("thermal", {}).get("maximum_c"),
        host_boot_id=host.get("boot_id"),
        commit_available_bytes=host.get("memory", {}).get("commit_available_bytes"),
        disk_busy_percent=host.get("disk", {}).get("busy_percent"),
        resident_model=resident_model,
        resident_credit_bytes=resident_bytes,
        runtime_identity_valid=capture_runtime_identity(profile),
        runtime_host_resident_bytes=runtime_host_resident,
        cpu_source=cpu_source,
    )



def capture_portable(profile):
    """Native tools/build only; an OS-visible sample cannot qualify inference."""
    import platform
    import socket
    import psutil

    from .host_metrics import PORTABLE_COLLECTOR_ID, read_host_metrics

    data = profile.data
    path = Path(data["host_metrics_path"])
    system = data["host_system"]
    if platform.system() != system or socket.gethostname().casefold() != data["host_id"].casefold():
        raise ValueError("Portable profile does not identify this executor")
    observed = read_host_metrics(path, data["host_id"], expected_system=system)
    if (observed["source"]["collector_id"] != PORTABLE_COLLECTOR_ID
            or observed["source"]["identity_check"] != "MATCHED"
            or observed["collection_status"] not in ("OBSERVED", "PARTIAL")):
        raise ValueError("Portable receipt unavailable or mismatched")
    memory, disk, cpu = (observed[name] for name in ("memory", "disk", "cpu"))
    # Native sample plus immediate conservative capacity check. Boot time is
    # a recorded estimate, not an attested unique physical-host identifier.
    boot = observed["source"]["boot_id"]
    if not isinstance(boot, str) or not re.fullmatch(r"psutil-boot-time:[0-9]+", boot):
        raise ValueError("Portable boot observation unavailable")
    if abs(int(boot.split(":")[1]) - psutil.boot_time()) > 2:
        raise ValueError("Portable receipt refers to a different boot")
    try:
        live_memory = psutil.virtual_memory()
        live_disk = psutil.disk_usage(str(path.parent))
    except psutil.Error as exc:
        raise ValueError("Portable live capacity unavailable") from exc
    hardware = data["hardware"]
    if (cpu["logical_processors"] != psutil.cpu_count(logical=True)
            or cpu["logical_processors"] != hardware["logical_processors"]
            or memory["total_bytes"] != live_memory.total
            or memory["total_bytes"] != hardware["host_memory_bytes"]
            or disk["total_bytes"] != live_disk.total
            or disk["total_bytes"] != hardware["disk_bytes"]
            or disk.get("volume_id") != path.parent.stat().st_dev
            or memory["available_bytes"] is None or disk["available_bytes"] is None
            or observed["values"]["cpu_percent"] is None
            or cpu["percent"] != observed["values"]["cpu_percent"]):
        raise ValueError("Portable capacity or configured volume binding mismatch")
    return Observation(
        observed["captured_at"], min(memory["available_bytes"], live_memory.available),
        cpu["percent"], disk_available_bytes=min(disk["available_bytes"], live_disk.free),
        host_boot_id=boot, cpu_source=cpu["source"],
    )

def capture_runtime_identity(profile):
    """Revalidate model/runtime/token pins at admission, including after startup."""
    data = profile.data
    if not data.get("require_runtime_identity"):
        return None
    try:
        from .settings import SETTINGS, read_runtime_identity
        from .compute_profile import MAX_IDENTITY_RESPONSE_BYTES

        if (
            SETTINGS.context_tokens > data["qualified_context_tokens"]
            or SETTINGS.max_output_tokens > data["qualified_output_tokens"]
        ):
            return False
        version, installed = read_runtime_identity(
            SETTINGS.ollama_base_url, timeout=0.5, limit=MAX_IDENTITY_RESPONSE_BYTES,
            lowercase_digest=True, expected_version=data["qualified_runtime_version"],
        )
        return version == data["qualified_runtime_version"] and all(
            installed.get(name) == digest for name, digest in data["model_digests"].items()
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
        return False


def resident_credit(profile, before, after, current, memory_stat, *, now=None):
    """Pure validation of the existing runtime's model and readonly cgroup view."""
    data = profile.data
    if not isinstance(before, list) or len(before) != 1 or before != after:
        return None, 0
    model = before[0]
    if not isinstance(model, dict):
        return None, 0
    name = model.get("name")
    if not isinstance(name, str) or name not in data.get("model_memory_bytes", {}):
        return None, 0
    pinned_digest = data.get("model_digests", {}).get(name)
    if not isinstance(pinned_digest, str) or not re.fullmatch(r"[0-9a-f]{64}", pinned_digest):
        return None, 0
    if model.get("digest") != pinned_digest:
        return None, 0
    context = model.get("context_length")
    if type(context) is not int or not 0 < context <= data.get("qualified_context_tokens", 0):
        return None, 0
    try:
        expiry_value = model["expires_at"]
        if not isinstance(expiry_value, str):
            return None, 0
        expiry = datetime.fromisoformat(expiry_value.replace("Z", "+00:00"))
        if expiry.tzinfo is None or expiry.utcoffset() is None:
            return None, 0
        expires = expiry.timestamp()
        if expires <= (time.time() if now is None else now) + 5:
            return None, 0
    except (ValueError, TypeError, KeyError, OverflowError, OSError):
        return None, 0
    if not isinstance(memory_stat, dict):
        return None, 0
    inactive = memory_stat.get("inactive_file")
    if (
        type(current) is not int
        or type(inactive) is not int
        or not 0 <= inactive <= current <= data["hardware"]["runtime_memory_bytes"]
    ):
        return None, 0
    # Use the live working set, excluding reclaimable inactive file cache and
    # the explicitly budgeted server overhead. Do not credit virtual/model size.
    allocated = max(0, current - inactive - data["resident_base_reserve_bytes"])
    return name, min(allocated, data["model_memory_bytes"][name])


def capture_resident_credit(profile):
    directory = profile.data.get("resident_memory_path")
    if not directory:
        return None, 0
    try:
        from .settings import SETTINGS, read_ollama_object

        if SETTINGS.context_tokens > profile.data["qualified_context_tokens"]:
            return None, 0

        def models():
            value = read_ollama_object(SETTINGS.ollama_base_url, "/api/ps", timeout=0.5, limit=131072)
            rows = value.get("models")
            if not isinstance(rows, list) or any(not isinstance(model, dict) for model in rows):
                raise ValueError("Invalid resident model observation")
            fields = ("name", "digest", "context_length", "expires_at")
            return [{key: model.get(key) for key in fields} for model in rows]

        before = models()
        root = Path(directory)
        current = int((root / "memory.current").read_text(encoding="ascii").strip())
        stat = {
            key: int(value)
            for key, value in (line.split() for line in (root / "memory.stat").read_text(encoding="ascii").splitlines())
        }
        return resident_credit(profile, before, models(), current, stat)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
        return None, 0  # Unknown residency retains the conservative full budget.


def active_queue_reservations(db, model_budgets):
    """Return admission-bound footprints for active attempts, with legacy fallback."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='compute_jobs'").fetchone():
        return []
    return _active_queue_reservations(db, model_budgets)


def _active_queue_reservations(db, model_budgets):
    """Read active attempts from the required queue schema exactly once."""
    maximum = max(model_budgets.values(), default=0)
    reservations = []
    for row in db.execute(
        """SELECT j.id,j.attempts,j.ram_mb,j.model,j.cloud_inflight,
                  r.model,r.provider_kind,r.memory_bytes,r.profile_sha256
           FROM compute_jobs j LEFT JOIN compute_resource_job_reservations r
             ON r.job_id=j.id AND r.attempt=j.attempts
           WHERE j.status='running' OR j.cloud_inflight=1 OR j.local_inflight=1"""
    ):
        requested = int(row[2]) * 1048576
        if row[7] is not None:
            # Retain the original admitted budget across profile changes.
            # A larger current qualification may increase, never shrink, it.
            memory = max(int(row[7]), int(model_budgets.get(row[5], 0))) if row[6] == "local" else int(row[7])
            source = "ADMISSION_BOUND"
            model = row[5]
        else:
            budget = 0 if row[4] else model_budgets.get(row[3], maximum)
            memory = max(requested, int(budget), 1048576 if row[4] else 0)
            source = "LEGACY_CONSERVATIVE"
            model = row[3]
        reservations.append({
            "job_id": row[0], "attempt": row[1], "model": model,
            "memory_bytes": memory, "admission_profile_sha256": row[8], "source": source,
        })
    return reservations


def active_queue_memory_bytes(db, model_budgets):
    return sum(row["memory_bytes"] for row in active_queue_reservations(db, model_budgets))


def reconcile_undispatched_inference(db, now):
    """Fence expired reservations that never acquired dispatch authority.

    Caller holds the existing write transaction. RUNNING requests are never
    reclaimed by time, including those written by earlier versions.
    """
    db.execute("""UPDATE compute_resource_permits SET state='NOT_DISPATCHED'
        WHERE lane='inference' AND state='RESERVED' AND lease_until<=?""", (now,))


def shared_inference_accounting(db, model_budgets, *, now=None):
    """One accounting view; only explicit admission transactions expire reservations."""
    if now is not None:
        reconcile_undispatched_inference(db, now)
    reservations = _active_queue_reservations(db, model_budgets)
    slots, memory = db.execute(
        """SELECT coalesce(sum(CASE WHEN lane='inference' THEN 1 ELSE 0 END),0),
           coalesce(sum(memory_bytes),0) FROM compute_resource_permits
           WHERE state IN ('RESERVED','RUNNING')"""
    ).fetchone()
    return len(reservations) + slots, memory + sum(row["memory_bytes"] for row in reservations)


def background_paused(db):
    has_pause = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='compute_background_admission'"
    ).fetchone()
    pause = db.execute("SELECT paused FROM compute_background_admission WHERE id=1").fetchone() if has_pause else None
    return pause is None or bool(pause[0])


def durable_guardian_required(db):
    """An installed coordinator cannot be downgraded by a process environment."""
    tables = {row[0] for row in db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' "
        "AND name IN ('compute_resource_policy','compute_resource_permits',"
        "'compute_resource_job_reservations')"
    )}
    if tables & {"compute_resource_policy", "compute_resource_permits"}:
        return True
    # A reservation-only projection can exist for legacy occupancy inspection.
    # It is not an installed coordinator unless it actually retains ownership.
    return ("compute_resource_job_reservations" in tables and db.execute(
        "SELECT 1 FROM compute_resource_job_reservations LIMIT 1"
    ).fetchone() is not None)


def _compute_queue_path():
    return Path(os.getenv("ORQEVIA_COMPUTE_QUEUE_DB", str(Path(os.getenv("ORQEVIA_DATA_DIR", "/data")) / "compute-queue.db")))


def _require_legacy_inference_available():
    """Fence unconfigured producers against an already-governed shared ledger.

    Standalone installations without a compute ledger retain compatibility.
    Never create a ledger, resume a pause, infer a profile, or bypass an
    installed guardian. Off-queue calls have no authenticated priority, so
    an installed Owner background pause holds them until proper admission.
    """
    if os.getenv("ORQEVIA_RESOURCE_GUARDIAN_PROFILE", "").strip():
        raise PermissionError("Resource guardian configuration changed before dispatch")
    path = _compute_queue_path()
    try:
        path.stat()
    except FileNotFoundError:
        return
    except OSError as exc:
        raise PermissionError("Shared inference ledger unavailable") from exc
    try:
        db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
        try:
            db.execute("BEGIN")
            if durable_guardian_required(db):
                raise PermissionError("Installed resource guardian requires configured admission")
            pause_table = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='compute_background_admission'"
            ).fetchone()
            if pause_table:
                pause = db.execute("SELECT paused FROM compute_background_admission WHERE id=1").fetchone()
                if pause is None or pause[0] != 0:
                    raise PermissionError("Shared inference held: OWNER_BACKGROUND_PAUSED")
        finally:
            db.close()
    except sqlite3.Error as exc:
        raise PermissionError("Shared inference ledger unavailable") from exc


@contextmanager
def _legacy_inference_permit():
    _require_legacy_inference_available()
    # Recheck before the actual dispatch rather than relying on a stale
    # admission decision if a guardian or pause was installed meanwhile.
    yield (_require_legacy_inference_available, lambda: None)


@contextmanager
def local_inference_permit(model, endpoint, *, context_tokens, output_tokens=None, timeout_seconds=120):
    """Opt-in shared background permit; only a validated closed response settles it.

    No configured guardian preserves standalone compatibility only. An installed
    guardian must use the existing canonical queue database; never create a second one.
    A transport failure retains the reservation until independent reconciliation.
    """
    if not os.getenv("ORQEVIA_RESOURCE_GUARDIAN_PROFILE", "").strip():
        with _legacy_inference_permit() as permit:
            yield permit
        return
    guardian = ResourceGuardian.from_environment()
    if guardian is None:
        raise PermissionError("Configured resource guardian unavailable")
    from .settings import SETTINGS

    if endpoint.rstrip("/") != SETTINGS.ollama_base_url.rstrip("/"):
        raise PermissionError("Inference endpoint outside resource guardian scope")
    data = guardian.profile.data
    for value, key in ((context_tokens, "qualified_context_tokens"), (output_tokens, "qualified_output_tokens")):
        if value is not None and (type(value) is not int or not 0 < value <= data.get(key, 0)):
            raise PermissionError("Inference token budget outside resource guardian scope")
    budget = data.get("model_memory_bytes", {}).get(model, 0)
    if not budget:
        raise PermissionError("Model memory budget unqualified")
    with _shared_inference_permit(guardian, Workload("inference", int(budget), priority=25,
                                                     inference=True, model=model), timeout_seconds) as permit:
        yield permit


@contextmanager
def cpu_embedding_permit(model_sha256, threads, *, bundle_sha256=None,
                         runtime_versions=None, timeout_seconds=75):
    """Reserve the existing inference slot for explicitly measured pinned CPU work."""
    if not os.getenv("ORQEVIA_RESOURCE_GUARDIAN_PROFILE", "").strip():
        with _legacy_inference_permit() as permit:
            yield permit
        return
    guardian = ResourceGuardian.from_environment()
    if guardian is None:
        raise PermissionError("Configured resource guardian unavailable")
    scope = guardian.profile.data.get("cpu_embedding")
    if (not scope or model_sha256 != scope["model_sha256"]
            or bundle_sha256 != scope["bundle_sha256"]
            or runtime_versions != scope["runtime_versions"]
            or type(threads) is not int or threads != scope["threads"]):
        raise PermissionError("CPU embedding runtime envelope unqualified")
    # CPU embedding is not an Ollama model; never grant Ollama resident credit.
    with _shared_inference_permit(guardian, Workload("inference", scope["memory_bytes"],
                                                    cpu_threads=threads, priority=25,
                                                    inference=True), timeout_seconds) as permit:
        yield permit


@contextmanager
def _shared_inference_permit(guardian, workload, timeout_seconds):
    data = guardian.profile.data
    number(timeout_seconds, minimum=0.001, maximum=86400)
    path = _compute_queue_path()
    uri = path.resolve().as_uri() + "?mode=rw"
    permit = uuid.uuid4().hex

    @contextmanager
    def connect():
        db = sqlite3.connect(uri, uri=True, timeout=5)
        try:
            with db:
                yield db
        finally:
            db.close()

    try:
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            state = db.execute("SELECT mode,recovering FROM compute_resource_policy WHERE id=1").fetchone()
            if state is None:
                raise PermissionError("Resource policy unavailable")
            active, reserved = shared_inference_accounting(db, data.get("model_memory_bytes", {}), now=guardian.clock())
            decision = guardian.profile.decide(
                guardian.observe(), workload,
                mode=state[0], active=active, reserved_bytes=reserved, owner_paused=background_paused(db),
                recovering=bool(state[1]), now=guardian.clock(),
            )
            db.execute("UPDATE compute_resource_policy SET recovering=? WHERE id=1", (int(decision.recovering),))
            if decision.admitted:
                now = guardian.clock()
                db.execute("INSERT INTO compute_resource_permits VALUES(?,?,?,?,NULL,NULL,?,?,?)",
                           (permit, "inference", workload.peak_memory_bytes, workload.cpu_threads, "RESERVED", now+timeout_seconds, now))
        if not decision.admitted:
            raise PermissionError("Shared inference held: " + decision.reason)
    except sqlite3.Error as exc:
        raise PermissionError("Shared inference ledger unavailable") from exc

    dispatched = False

    def dispatch():
        nonlocal dispatched
        # No external execution is permitted before this durable fence commits.
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if background_paused(db):
                raise PermissionError("Shared inference held: OWNER_BACKGROUND_PAUSED")
            changed = db.execute(
                """UPDATE compute_resource_permits SET state='RUNNING'
                WHERE id=? AND lane='inference' AND state='RESERVED' AND lease_until>?""",
                (permit, guardian.clock()),
            )
            if changed.rowcount != 1:
                raise PermissionError("Shared inference dispatch reservation expired or already used")
        dispatched = True

    def complete():
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute(
                "UPDATE compute_resource_permits SET state='COMPLETED' WHERE id=? AND lane='inference' AND state='RUNNING'",
                (permit,),
            )
            if changed.rowcount != 1:
                raise RuntimeError("Shared inference permit settlement failed")

    try:
        yield dispatch, complete
    finally:
        # The same durable fence makes an undispatched reservation safe to
        # release; no client exception, PID or timeout settles RUNNING work.
        if not dispatched:
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("""UPDATE compute_resource_permits SET state='NOT_DISPATCHED'
                    WHERE id=? AND lane='inference' AND state='RESERVED'""", (permit,))


class ResourceGuardian:
    def __init__(self, profile, *, sampler=capture, clock=time.time):
        self.profile, self.sampler, self.clock = profile, sampler, clock

    @classmethod
    def from_environment(cls):
        path = os.getenv("ORQEVIA_RESOURCE_GUARDIAN_PROFILE", "").strip()
        if not path:
            return None
        try:
            return cls(Profile.read(path))
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
            # An explicit opt-in is an enforcement boundary, not a hint.
            # Never expose configuration contents or silently drop admission.
            raise PermissionError("Configured resource guardian unavailable") from None

    def install(self, db):
        db.executescript("""
            CREATE TABLE IF NOT EXISTS compute_resource_policy(
                id INTEGER PRIMARY KEY CHECK(id=1), mode TEXT NOT NULL,
                recovering INTEGER NOT NULL DEFAULT 0, updated_at REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS compute_resource_decisions(
                job_id TEXT PRIMARY KEY, reason TEXT NOT NULL, selected_mode TEXT NOT NULL,
                effective_mode TEXT NOT NULL, admitted INTEGER NOT NULL, observed_at REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS compute_resource_job_reservations(
                job_id TEXT NOT NULL, attempt INTEGER NOT NULL CHECK(attempt>0),
                model TEXT NOT NULL, provider_kind TEXT NOT NULL,
                memory_bytes INTEGER NOT NULL CHECK(memory_bytes>0),
                profile_sha256 TEXT NOT NULL, admitted_at REAL NOT NULL,
                PRIMARY KEY(job_id,attempt));
            CREATE TABLE IF NOT EXISTS compute_resource_outcomes(
                job_attempt TEXT PRIMARY KEY, task_class TEXT NOT NULL, model TEXT,
                duration_seconds REAL NOT NULL, actual_cost_usd REAL, recorded_at REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS compute_resource_permits(
                id TEXT PRIMARY KEY, lane TEXT NOT NULL, memory_bytes INTEGER NOT NULL,
                cpu_threads INTEGER NOT NULL, pid INTEGER, process_started REAL,
                state TEXT NOT NULL, lease_until REAL NOT NULL, created_at REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS compute_resource_process_keys(
                key_hash TEXT PRIMARY KEY, request_hash TEXT NOT NULL, permit_id TEXT NOT NULL,
                receipt_json TEXT);
        """)
        db.execute(
            "INSERT OR IGNORE INTO compute_resource_policy VALUES(1,?,0,?)", (self.profile.data["mode"], self.clock())
        )

    def set_mode(self, db, mode):
        if mode not in MODES:
            raise ValueError("Unknown operating mode")
        db.execute("UPDATE compute_resource_policy SET mode=?,updated_at=? WHERE id=1", (mode, self.clock()))
        return self.status(db)

    def status(self, db):
        row = db.execute("SELECT mode,recovering,updated_at FROM compute_resource_policy WHERE id=1").fetchone()
        permits = [
            dict(r)
            for r in db.execute(
                "SELECT id,lane,pid,state,lease_until FROM compute_resource_permits WHERE state IN ('RESERVED','RUNNING')"
            )
        ]
        return {
            "configured": True,
            "mode": row[0],
            "recovering": bool(row[1]),
            "updated_at": row[2],
            "profile_sha256": self.profile.digest,
            "qualified_concurrency": self.profile.data["qualified_concurrency"],
            "qualification": self.profile.data.get("qualification", "UNVERIFIED"),
            "changes_owner_pause": False,
            "unregistered_process_control": False,
            "active_tool_permits": [permit for permit in permits if permit["lane"] != "inference"],
            "active_inference_permits": [permit for permit in permits if permit["lane"] == "inference"],
            "active_queue_reservations": active_queue_reservations(db, self.profile.data.get("model_memory_bytes", {})),
        }

    def observe(self):
        try:
            return self.sampler(self.profile)
        except (OSError, ValueError, KeyError, TypeError):
            return Observation(self.clock(), None, None)

    def admit(self, db, job, provider):
        row = db.execute("SELECT mode,recovering FROM compute_resource_policy WHERE id=1").fetchone()
        owner_paused = background_paused(db)
        # Cloud decisions keep their existing provider/data/cost authority. A
        # mode change cannot bypass the background pause by routing off host.
        local = provider.kind == "local"
        observation = self.observe()
        # Admission follows the resolved provider. Ordinary jobs may select a
        # role/automatic routing and deliberately leave requested model empty.
        budget = self.profile.data.get("model_memory_bytes", {}).get(provider.model, 0)
        workload = Workload(
            "inference",
            max(int(job["ram_mb"]) * 1048576, int(budget)) if local else 1048576,
            priority=int(job["priority"]),
            gpu_memory_bytes=int(job["vram_mb"]) * 1048576 if local else 0,
            inference=True,
            model=provider.model if local else None,
        )
        active, reserved = shared_inference_accounting(db, self.profile.data.get("model_memory_bytes", {}), now=self.clock())
        decision = self.profile.decide(
            observation,
            workload,
            mode=row[0],
            active=active,
            reserved_bytes=reserved,
            owner_paused=owner_paused,
            recovering=bool(row[1]),
            now=self.clock(),
        )
        if local and not budget and decision.admitted:
            decision = Decision(
                False,
                decision.selected_mode,
                decision.effective_mode,
                "MODEL_MEMORY_BUDGET_UNQUALIFIED",
                decision.concurrency,
                decision.recovering,
                decision.unknown_metrics,
            )
        old = db.execute(
            "SELECT reason,selected_mode,effective_mode,admitted FROM compute_resource_decisions WHERE job_id=?",
            (job["id"],),
        ).fetchone()
        values = (decision.reason, decision.selected_mode, decision.effective_mode, int(decision.admitted))
        if old is None or tuple(old) != values:
            db.execute(
                "INSERT OR REPLACE INTO compute_resource_decisions VALUES(?,?,?,?,?,?)",
                (job["id"], *values, self.clock()),
            )
        db.execute("UPDATE compute_resource_policy SET recovering=? WHERE id=1", (int(decision.recovering),))
        if decision.admitted:
            # The caller claims the job in this same BEGIN IMMEDIATE transaction.
            db.execute(
                "INSERT INTO compute_resource_job_reservations VALUES(?,?,?,?,?,?,?)",
                (job["id"], int(job["attempts"]) + 1, provider.model, provider.kind,
                 workload.peak_memory_bytes, self.profile.digest, self.clock()),
            )
        return decision

    def record_outcome(self, db, job, actual_cost):
        if not job.get("started_at"):
            return
        timings = json.loads(job.get("timings_json") or "{}")
        start = timings.get("admitted_at")
        if start is None:
            if job["attempts"] > 1:
                return  # Legacy retries do not expose an independent attempt start.
            start = datetime.fromisoformat(job["started_at"]).astimezone(timezone.utc).timestamp()
        elapsed = self.clock() - start
        if not math.isfinite(elapsed) or elapsed < 0:
            return  # Clock discontinuity is not a measured zero-second execution.
        db.execute(
            "INSERT OR IGNORE INTO compute_resource_outcomes VALUES(?,?,?,?,?,?)",
            (
                str(job["id"]) + ":" + str(job["attempts"]),
                job.get("task_class", "auto"),
                job.get("model"),
                elapsed,
                actual_cost,
                self.clock(),
            ),
        )

    def estimates(self, db):
        rows = db.execute(
            "SELECT task_class,model,count(*),avg(duration_seconds),min(duration_seconds),max(duration_seconds) FROM compute_resource_outcomes GROUP BY task_class,model ORDER BY task_class,model"
        ).fetchall()
        return [
            {
                "task_class": r[0],
                "model": r[1],
                "samples": r[2],
                "mean_seconds": r[3],
                "minimum_seconds": r[4],
                "maximum_seconds": r[5],
                "uncertainty": "INSUFFICIENT_SAMPLES" if r[2] < 10 else "OBSERVED_RANGE_NOT_CONFIDENCE_BOUND",
                "scope": "EXECUTION_WALL_TIME_NOT_CPU_ENERGY_OR_SEMANTIC_QUALITY",
            }
            for r in rows
        ]
