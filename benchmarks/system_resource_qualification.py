"""Measure the common cgroup for a disposable, three-role core stack on hosted Linux CI."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import platform
import secrets
import statistics
import subprocess
import tempfile
import time
import uuid

IMAGE = "orqevia:resource-qualification"
OLLAMA = "ollama/ollama@sha256:da6e0dc5651df159e45686fd663c4dbe1624a52c44d7280eeac1551d8f865532"
LIMITS = {"backend": 1536, "interface": 768, "ollama": 1024}
CGROUP = Path("/sys/fs/cgroup")
BENCHMARKS = Path(__file__).resolve().parent


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def run(*args, env=None, timeout=180):
    return subprocess.run(
        args,
        check=True,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
        env=env,
    ).stdout.strip()


def docker(*args, **kwargs):
    return run("docker", *args, **kwargs)


def inspect(identifier):
    return json.loads(docker("inspect", identifier))[0]


def counters(path):
    return {key: int(value) for key, value in (line.split() for line in path.read_text().splitlines())}


def snapshot(path):
    return {
        "current_bytes": int((path / "memory.current").read_text()),
        "peak_bytes": int((path / "memory.peak").read_text()),
        "swap_bytes": int((path / "memory.swap.current").read_text()),
        "memory_events": counters(path / "memory.events"),
        "memory_stat": counters(path / "memory.stat"),
        "cpu_stat": counters(path / "cpu.stat"),
        "io_stat": (path / "io.stat").read_text(),
    }


def host_memory():
    rows = (Path("/proc/meminfo").read_text()).splitlines()
    return {
        row.split()[0].rstrip(":"): int(row.split()[1]) * 1024
        for row in rows
        if row.startswith(("MemAvailable:", "MemTotal:"))
    }


def group_for(pid):
    lines = Path(f"/proc/{pid}/cgroup").read_text().splitlines()
    unified = [line[3:] for line in lines if line.startswith("0::")]
    require(len(unified) == 1, "Expected cgroup v2")
    return CGROUP / unified[0].lstrip("/")


def read_groups(groups):
    return {name: snapshot(path) for name, path in groups.items()}


def validate_snapshot(data):
    for name, sample in data.items():
        require(sample["swap_bytes"] == 0, f"{name}: unexpected swap")
        for event in ("oom", "oom_kill", "max"):
            require(sample["memory_events"][event] == 0, f"{name}: memory limit event {event}")
        require(sample["peak_bytes"] >= sample["current_bytes"], f"{name}: invalid peak")


def wait_ready(backend):
    code = (
        "import ssl,urllib.request;"
        "o=urllib.request.build_opener(urllib.request.ProxyHandler({}),"
        "urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile='/qualification-ca.crt')));"
        "urls=['http://127.0.0.1:8000/health','https://interface:8443/pwa/',"
        "'http://ollama:11434/api/version'];"
        "assert all(o.open(url,timeout=3).status==200 for url in urls)"
    )
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        try:
            docker("exec", backend, "python", "-c", code, timeout=15)
            return
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            time.sleep(1)
    raise RuntimeError("Core stack did not become ready in 120 seconds")


def trial(mode, pair, *, driver, revision):
    name = "oqqual" + uuid.uuid4().hex[:14]
    parent_name = name + ".slice" if driver == "systemd" else name
    parent_arg = parent_name if driver == "systemd" else "/" + parent_name
    containers = {role: name + "-" + role for role in LIMITS}
    volumes = [name + "-data", name + "-models"]
    env = {
        **os.environ,
        "ORQEVIA_SPINE_TOKEN": secrets.token_hex(32),
        "ORQEVIA_PWA_OWNER_ACCOUNT_ID": "qualification-" + name,
    }
    settings = {
        "ORQEVIA_DATA_DIR": "/data",
        "ORQEVIA_COMPUTE_QUEUE_DB": "/data/compute-queue.db",
        "ORQEVIA_LOCAL_ONLY": "1",
        "ORQEVIA_MAX_JOB_COST_USD": "0",
        "ORQEVIA_DAILY_COST_USD": "0",
        "ORQEVIA_MEDIA_MAX_COST_USD": "0",
        "ORQEVIA_HIGGSFIELD_ENABLED": "0",
        "ORQEVIA_PUBLIC_AGENT_TRACE": "0",
        "ORQEVIA_OPEN_ACCESS": "0",
        "ORQEVIA_PWA_ACCESS_MODE": "pairing",
        "ORQEVIA_INDEPENDENT_AI": "0",
        "ORQEVIA_CHINA_CLOUD": "0",
        "ORQEVIA_OTEL_ENABLED": "0",
        "ORQEVIA_BACKGROUND_INFERENCE_LIMIT": "0",
        "ORQEVIA_QUEUE_CONCURRENCY": "1",
        "ORQEVIA_PIF_ENABLED": "1",
        "ORQEVIA_TENANT_ID": "personal",
        "ORQEVIA_RUNTIME_REVISION": revision,
        "OLLAMA_BASE_URL": "http://ollama:11434",
        "PYTHONPATH": "/app",
    }
    env_args = ["-e", "ORQEVIA_SPINE_TOKEN", "-e", "ORQEVIA_PWA_OWNER_ACCOUNT_ID"]
    for key, value in settings.items():
        env_args.extend(("-e", f"{key}={value}"))
    output = {"pair": pair, "mode": mode, "host_before": host_memory()}
    try:
        docker("network", "create", "--internal", name)
        require(inspect(name)["Internal"], "Expected internal network")
        for volume in volumes:
            docker("volume", "create", volume)
        with tempfile.TemporaryDirectory(prefix="oqqual-tls-") as tmp:
            tls = Path(tmp) / "tls"
            tls.mkdir()
            code = [
                "openssl",
                "req",
                "-x509",
                "-newkey",
                "rsa:2048",
                "-nodes",
                "-days",
                "1",
                "-subj",
                "/CN=interface",
                "-addext",
                "subjectAltName=DNS:interface",
                "-keyout",
                str(tls / "server.key"),
                "-out",
                str(tls / "server.crt"),
            ]
            run(*code)
            tls.chmod(0o755)
            # Docker can mount the files regardless of host directory permissions.
            # Both service images need read access to these disposable fixture files.
            (tls / "server.key").chmod(0o644)
            (tls / "server.crt").chmod(0o644)
            started = time.perf_counter_ns()
            for role in ("ollama", "backend", "interface"):
                limit = str(LIMITS[role]) + "m"
                args = [
                    "run",
                    "-d",
                    "--name",
                    containers[role],
                    "--network",
                    name,
                    "--network-alias",
                    role,
                    "--cap-drop",
                    "ALL",
                    "--security-opt",
                    "no-new-privileges",
                    "--cgroupns",
                    "private",
                    "--cgroup-parent",
                    parent_arg,
                    "--memory",
                    limit,
                    "--memory-swap",
                    limit,
                    "--cpus",
                    "2",
                ]
                if role == "ollama":
                    args += ["-e", "OLLAMA_NO_CLOUD=1", "-v", volumes[1] + ":/root/.ollama", OLLAMA]
                else:
                    args += env_args + ["-v", volumes[0] + ":/data"]
                    if role == "backend":
                        args += [
                            "-v",
                            str(BENCHMARKS) + ":/qualification:ro",
                            "-v",
                            str(tls / "server.crt") + ":/qualification-ca.crt:ro",
                            IMAGE,
                        ]
                    else:
                        args += [
                            "-e",
                            "ORQEVIA_BACKEND_BASE_URL=http://backend:8000",
                            "-e",
                            "ORQEVIA_PWA_ORIGIN=https://interface:8443",
                            "-v",
                            str(tls) + ":/run/orqevia-tls:ro",
                            IMAGE,
                            "python",
                            "-m",
                            "uvicorn",
                            "app.interface_server:app",
                            "--host",
                            "0.0.0.0",
                            "--port",
                            "8443",
                            "--no-proxy-headers",
                            "--ssl-keyfile",
                            "/run/orqevia-tls/server.key",
                            "--ssl-certfile",
                            "/run/orqevia-tls/server.crt",
                        ]
                docker(*args, env=env)
            wait_ready(containers["backend"])
            output["startup_ns"] = time.perf_counter_ns() - started
            groups = {}
            for role, identifier in containers.items():
                observed = inspect(identifier)
                cfg = observed["HostConfig"]
                require(observed["State"]["Running"], f"{role}: not running")
                require(not cfg["Privileged"] and not cfg["PortBindings"], f"{role}: unsafe runtime")
                require("ALL" in cfg["CapDrop"] and "no-new-privileges" in " ".join(cfg["SecurityOpt"]), role)
                require(set(observed["NetworkSettings"]["Networks"]) == {name}, role)
                require(cfg["Memory"] == LIMITS[role] * 1024**2 and cfg["MemorySwap"] == cfg["Memory"], role)
                if role != "ollama":
                    require(observed["Config"]["User"] == "1001", role)
                groups[role] = group_for(observed["State"]["Pid"])
            parents = {path.parent for path in groups.values()}
            require(len(parents) == 1, "Services have no unique common cgroup")
            parent = parents.pop()
            require(parent.name == parent_name, "Unexpected aggregate cgroup")
            require(
                {path for path in parent.iterdir() if path.is_dir()} == set(groups.values()),
                "Unrelated cgroups inside aggregate",
            )
            groups["aggregate"] = parent
            output["startup"] = read_groups(groups)
            cmd = ("docker", "exec", containers["backend"], "python", "/qualification/system_resource_workload.py")
            output["fixture"] = json.loads(run(*cmd, "prepare", timeout=120))
            time.sleep(2)
            output["idle"] = read_groups(groups)
            samples = []
            with tempfile.TemporaryFile(mode="w+t") as stdout, tempfile.TemporaryFile(mode="w+t") as stderr:
                started = time.monotonic()
                with subprocess.Popen((*cmd, mode), stdout=stdout, stderr=stderr, text=True) as proc:
                    try:
                        while proc.poll() is None:
                            require(time.monotonic() - started < 240, "Workload timeout")
                            samples.append(int((parent / "memory.current").read_text()))
                            time.sleep(0.05)
                    finally:
                        if proc.poll() is None:
                            proc.kill()
                    stdout.seek(0)
                    stderr.seek(0)
                    require(proc.returncode == 0, "Workload failed: " + stderr.read()[-2000:])
                    output["workload"] = json.loads(stdout.read())
            output["samples_bytes"] = samples
            output["after"] = read_groups(groups)
            time.sleep(2)
            output["settled"] = read_groups(groups)
            output["host_after"] = host_memory()
            # Keep all raw snapshots and measurements, including any degradation.
            for phase in ("startup", "idle", "after", "settled"):
                validate_snapshot(output[phase])
            require(bool(samples), "No aggregate samples")
            require(
                {path for path in parent.iterdir() if path.is_dir()}
                == {path for role, path in groups.items() if role != "aggregate"},
                "Cgroup membership changed",
            )
            for role, identifier in containers.items():
                state = inspect(identifier)["State"]
                require(state["Running"] and not state["OOMKilled"], f"{role}: unhealthy")
            workload = output["workload"]
            require(
                [workload[key]["passed"] for key in ("deterministic", "simulation", "interface")] == [50, 12, 24],
                "Workload incomplete",
            )
            require(
                workload["deterministic"]["model_calls"] == workload["models_installed_or_loaded"] == 0,
                "Unexpected model invocation",
            )
            output["metrics"] = {
                "lifetime_peak_bytes": output["settled"]["aggregate"]["peak_bytes"],
                "sampled_workload_peak_bytes": max(samples),
                "idle_bytes": output["idle"]["aggregate"]["current_bytes"],
                "settled_bytes": output["settled"]["aggregate"]["current_bytes"],
                "workload_cpu_usec": output["after"]["aggregate"]["cpu_stat"]["usage_usec"]
                - output["idle"]["aggregate"]["cpu_stat"]["usage_usec"],
                "workload_wall_ns": workload["elapsed_ns"],
                "scenario_response_bytes": workload["simulation"]["response_bytes"],
            }
    except Exception as exc:
        output["error"] = str(exc)
    finally:
        for identifier in containers.values():
            subprocess.run(
                ("docker", "rm", "-f", identifier), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30
            )
        for volume in volumes:
            subprocess.run(
                ("docker", "volume", "rm", volume), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30
            )
        subprocess.run(
            ("docker", "network", "rm", name), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30
        )
    return output


def summarize(trials):
    require(len(trials) == 6 and not any("error" in item for item in trials), "Incomplete trials")
    digests = [item["workload"]["simulation"]["summary_sha256"] for item in trials]
    require(len(digests[0]) == 12 and all(item == digests[0] for item in digests), "Seeded results differ")
    summary = {}
    for field in trials[0]["metrics"]:
        values = {
            mode: [item["metrics"][field] for item in trials if item["mode"] == mode] for mode in ("retain", "compact")
        }
        require(all(len(row) == 3 for row in values.values()), "Expected three repetitions per mode")
        summary[field] = {
            mode: {"median": statistics.median(row), "min": min(row), "max": max(row)} for mode, row in values.items()
        }
    require(
        all(
            next(t for t in trials if t["pair"] == pair and t["mode"] == "compact")["metrics"][
                "scenario_response_bytes"
            ]
            < next(t for t in trials if t["pair"] == pair and t["mode"] == "retain")["metrics"][
                "scenario_response_bytes"
            ]
            for pair in (1, 2, 3)
        ),
        "Compact mode did not reduce response bytes in every pair",
    )
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    require(
        os.getenv("GITHUB_ACTIONS") == "true" and os.getenv("RUNNER_ENVIRONMENT") == "github-hosted",
        "Only isolated GitHub-hosted runners are permitted",
    )
    require(
        os.getenv("DOCKER_HOST", "unix:///var/run/docker.sock") == "unix:///var/run/docker.sock",
        "Remote Docker is forbidden",
    )
    require(
        json.loads(docker("context", "inspect"))[0]["Endpoints"]["docker"]["Host"] == "unix:///var/run/docker.sock",
        "Unexpected Docker context",
    )
    info = json.loads(docker("info", "--format", "{{json .}}"))
    driver = info["CgroupDriver"]
    require(info["CgroupVersion"] == "2" and driver in ("systemd", "cgroupfs"), "Unsupported cgroup layout")
    revision = run("git", "rev-parse", "HEAD")
    image = json.loads(docker("image", "inspect", IMAGE))[0]
    require(image["Config"]["Labels"]["org.opencontainers.image.revision"] == revision, "Image revision mismatch")
    model_image = json.loads(docker("image", "inspect", OLLAMA))[0]
    require(OLLAMA in model_image["RepoDigests"], "Model runtime digest mismatch")
    report = {
        "schema": "orqevia.core-stack-resource-qualification.v1",
        "status": "INCOMPLETE",
        "revision": revision,
        "architecture": platform.machine(),
        "kernel": platform.release(),
        "runtime_image": image["Id"],
        "ollama_image": model_image["Id"],
        "ollama_reference": OLLAMA,
        "cgroup_driver": driver,
        "role_limits_mib": LIMITS,
        "role_cpu_limit": 2,
        "trials": [],
    }
    try:
        for pair in (1, 2, 3):
            for mode in ("retain", "compact") if pair % 2 else ("compact", "retain"):
                result = trial(mode, pair, driver=driver, revision=revision)
                report["trials"].append(result)
                args.output.write_text(json.dumps(report, indent=2))
                require("error" not in result, result.get("error"))
                print(json.dumps({"pair": pair, "mode": mode, "metrics": result["metrics"]}), flush=True)
        report["summary"] = summarize(report["trials"])
        report["status"] = "PASS_ISOLATED_CORE_STACK"
        print(json.dumps(report["summary"], indent=2), flush=True)
    finally:
        args.output.write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
