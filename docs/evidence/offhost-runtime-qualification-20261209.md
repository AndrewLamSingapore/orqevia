# Off-host deterministic runtime qualification — 9 December 2026

Status: **PASS — bounded deterministic execution on a disposable hosted Linux runner.** This is neither permanent cloud deployment nor model-inference qualification.

- Reviewed application source: [9081df8b6accf54d70759e6cd89a46980977d963](https://github.com/AndrewLamSingapore/orqevia/tree/9081df8b6accf54d70759e6cd89a46980977d963).
- Qualification workflow candidate: [4eda2849c36814d91207ecde587fa53921eee84f](https://github.com/AndrewLamSingapore/orqevia/commit/4eda2849c36814d91207ecde587fa53921eee84f), [PR 583](https://github.com/AndrewLamSingapore/orqevia/pull/583).
- [Successful workflow](https://github.com/AndrewLamSingapore/orqevia/actions/runs/48301251357), [job 148293824102](https://github.com/AndrewLamSingapore/orqevia/actions/runs/48301251357/job/148293824102). All job steps passed, including artifact upload and cleanup.
- Runner: Ubuntu 24.04, existing Dockerfile and Python 3.12 runtime; anonymous public source acquisition and detached revision check. Dependency acquisition and image build used network access; only the running test container was isolated.

## Measured acceptance

| Gate | Observed result |
| --- | --- |
| Actual app.production_entry:app HTTP objective/artifact benchmark | 50/50 passed |
| Model calls in benchmark | 0 |
| Median / p95 / maximum roundtrip latency | 8.68 / 9.41 / 35.74 ms |
| Runtime external networking | Docker network mode none; only loopback interface asserted before both launches |
| Invalid local access | 3/3 denied with HTTP 403 (invalid Host, cross-origin POST, missing Origin) |
| Recovery | Completed task and identical artifact SHA-256 after container removal and recreation using disposable persistent volume |
| Evidence upload and disposable resource cleanup | Passed |

The benchmark uses model-free deterministic SHA-256 tasks, not language-model inference, representative hardware throughput, authenticated remote gateway access, or a broad security assessment. No owner workstation connectivity, private data, paid provider credentials or live production storage was required for the exercise. Actual physical shutdown of ABEX and DELL was not observed.

## Durable receipt summary

The workflow reported the following benchmark result:

```json
{"cases":50,"entrypoint":"app.production_entry:app","kind":"deterministic_objective_artifact_http","latency_ms":{"max":35.74,"median":8.68,"p95":9.41},"model_calls":0,"passed":50,"scope":"disposable off-host Docker; not model or ABEX production latency"}
```

The job logged: PASS: identical artifact and completed task after container recreation.

GitHub Actions artifact [16283371598](https://github.com/AndrewLamSingapore/orqevia/actions/runs/48301251357/artifacts/16283371598), offhost-runtime-evidence, 1012 bytes. GitHub-reported archive digest: sha256:39e4f0c1b427ac450c8e4f067a2466c3cfd9326eb6a8733e3c266f13f1f325b6. Expires 23 December 2026 UTC. Digest is the service-reported archive digest, not independently recalculated here. This record preserves the verified summary, not a copy of the original archive or a cryptographically signed attestation.

## Repeat execution and independent synthetic backup restoration

[Run 48302267840](https://github.com/AndrewLamSingapore/orqevia/actions/runs/48302267840/job/148297405372) repeated 50/50 deterministic cases, median 6.58 ms, p95 6.89 ms, maximum 26.68 ms. It then verified a quiesced synthetic data-volume archive, rejected an altered archive by SHA-256 mismatch, restored into an empty independent volume, recovered the identical artifact and completed task, and passed 5/5 additional deterministic cases (median 6.59 ms, maximum 24.19 ms, zero model calls). Both gateway instances used loopback-only runtime networking. The test demonstrates disposable synthetic backup restoration, not a production backup or independently hosted disaster-recovery site.

[PR 585](https://github.com/AndrewLamSingapore/orqevia/pull/585) passed the broader CI gates and merged at `d708c6ef79bf17da2c1b7213da018ad4cb2b2836`. [Artifact 16283422443](https://github.com/AndrewLamSingapore/orqevia/actions/runs/48302267840/artifacts/16283422443), 1636 bytes, GitHub-reported archive digest sha256:14b85b8d72cdccfdc0590eadb5def2d272386bc43a892274d739b5fe8cdcdb91, expires 23 December 2026 UTC. Archive digest not independently recalculated. Prior evidence is preserved.

## Advancement boundary

Continue the existing [cloud qualification plan](../../labs/csd/infrastructure/CLOUD-QUALIFICATION.md). This test supplies bounded off-host gateway and container-recreation evidence; it does not satisfy persistent host reboot, authenticated TLS service, independent backup restore, monitoring or physical-workstation-offline gates C0–C6. No provider/account/region or monthly budget was selected. Do not provision a new paid host, change billing, enable unrestricted access or activate paid inference without the approved target and explicit budget. Preserve the current owner installation and isolation. PR 583 subsequently passed all broader CI gates and merged at `84b198ab8796ba0b0b4d5a7e36c03803e26fff21`.
