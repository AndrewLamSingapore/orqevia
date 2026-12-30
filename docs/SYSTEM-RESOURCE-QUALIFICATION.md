# Operational resource qualification (isolated core stack)

This is a reproducible acceptance protocol, not a claim of a completed or universally applicable certification. The prior trajectory-retention microbenchmark measured only that comparison; it does not measure total system memory.

## Measured scope

The source revision and native runtime image ID are recorded separately on GitHub-hosted Linux amd64 and arm64. Each trial creates a fresh internal-only Docker network, fresh synthetic data and model volumes, and a private common cgroup containing exactly the following roles:

* Canonical non-root production backend, including its embedded shared worker runtime.
* Canonical non-root HTTPS interface, using a disposable verified TLS certificate.
* Pinned real Ollama runtime, with no downloaded or loaded model weights.

No ABEX, private host, production data, external inference provider, external network traffic, browser process, GPU, optional coaching/intelligence or observability services, tunnel, or native knowledge bridge is included. The empty model runtime is deliberately not evidence of loaded-model RAM or inference throughput. Host MemTotal/MemAvailable are contextual only, not isolated application memory. Docker daemon, runner and host OS overhead are not attributable to the measured cgroup.

## Protocol and acceptance

Alternate three paired fresh retained/compact trials per architecture. Each mixed workload exercises 50 deterministic objective/artifact roundtrips, 12 authenticated 2,000-sample/30-step synthetic scenario/evidence roundtrips and 24 verified HTTPS interface reads with three concurrent client lanes. Both modes must return identical seeded numeric summaries, persist correctly scoped evidence, retain trajectories only when requested and perform zero model calls. Invalid/unauthenticated requests must be rejected. No execution authority is granted to the fixture model. Background queue admission is paused.

The API keeps trajectory retention enabled by default for compatibility. Explicit boolean false omits only trajectories. Scenario requests are bounded to 10,000 samples, 10,000 steps and 200,000 sampled transitions per request; requests outside the contract fail validation. These are conservative admission limits for this API, not demonstrated SLA or universal capacity.

Record aggregate and per-role kernel cgroup v2 memory.current, lifetime memory.peak (includes startup, preparation and workload), detailed memory.stat, memory.events, swap, cpu.stat, and io.stat. Sample aggregate memory.current during the workload at approximately 50 ms intervals; this sampled peak is a lower bound, distinct from the kernel lifetime peak. Report idle and post-workload settled memory, workload CPU and wall time, response bytes and individual operation timings; preserve all raw trials and min/median/max, including regressions. The benchmark client runs inside the backend cgroup; its resource use is included. Aggregate memory is measured directly, never computed by summing independent role peaks.

A passing workflow establishes that this exact bounded core stack completed the declared model-free workload without OOM/limit events or swap, with preserved seeded numeric summaries and a smaller compact response in each pair. It does not guarantee that aggregate peak or CPU will improve, or claim a production SLA. Report measured differences regardless of direction. A failed or incomplete run is not a certification.

Full installed-estate operational acceptance requires independently identified host inventory, loaded models and accelerator allocations, client resource usage, actual role topology and authorized representative workloads, sustained and fault/recovery testing, deployment/rollback evidence and production post-deployment verification. That is a separate gate. ABEX remains excluded.
