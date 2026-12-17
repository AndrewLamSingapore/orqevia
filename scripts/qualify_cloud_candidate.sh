#!/usr/bin/env bash
# GitHub-hosted synthetic runner only; never attach owner data or start models.
set -euo pipefail
if [[ "$#" -gt 1 || ("${1:-}" != "" && "${1:-}" != "--model-mount-only") ]]; then
  echo "Unsupported qualification scope" >&2
  exit 2
fi
test "${GITHUB_ACTIONS:-}" = true
test "${RUNNER_ENVIRONMENT:-}" = github-hosted
: "${ORQEVIA_QUALIFICATION_RUN:?missing fixture run identity}"
: "${RUNNER_TEMP:?missing runner temp}"
export ORQEVIA_IMAGE=orqevia:least-privilege
export ORQEVIA_SPINE_TOKEN=synthetic-cloud-fixture-only
export ORQEVIA_CLOUD_DATA_VOLUME="orqevia-cloud-ci-${ORQEVIA_QUALIFICATION_RUN}-data"
export ORQEVIA_CLOUD_MODEL_VOLUME="orqevia-cloud-ci-${ORQEVIA_QUALIFICATION_RUN}-models"
export OLLAMA_IMAGE=ollama/ollama:synthetic-not-pulled
export CADDY_IMAGE=caddy:synthetic-not-pulled
export CLOUDFLARED_IMAGE=cloudflare/cloudflared:synthetic-not-pulled
export ORQEVIA_RUNTIME_REVISION="$(git rev-parse HEAD)"
project="orqevia-cloud-ci-${ORQEVIA_QUALIFICATION_RUN}"
scratch="$(mktemp -d "$RUNNER_TEMP/orqevia-cloud.XXXXXX")"
umask 077
cat > "$scratch/ci-only.yml" <<EOF
services:
  backend:
    network_mode: none
    ports: !reset []
    labels:
      com.orqevia.qualification-run: "$ORQEVIA_QUALIFICATION_RUN"
  # Test the real model mount using the already-built Python image, not Ollama.
  ollama:
    image: "$ORQEVIA_IMAGE"
    network_mode: none
    user: "0:0"
    read_only: true
    cap_drop: [ALL]
    security_opt: [no-new-privileges:true]
    healthcheck:
      disable: true
    labels:
      com.orqevia.qualification-run: "$ORQEVIA_QUALIFICATION_RUN"
EOF
compose() {
  docker compose --env-file /dev/null -p "$project" -f docker-compose.yml -f deploy/compose.cloud-candidate.yml -f "$scratch/ci-only.yml" "$@"
}
owns() {
  test "$(docker volume inspect "$1" --format '{{index .Labels "com.orqevia.qualification-run"}}' 2>/dev/null)" = "$ORQEVIA_QUALIFICATION_RUN"
}
cleanup() {
  set +e
  ids="$(docker ps -aq --filter "label=com.docker.compose.project=$project")"
  for id in $ids; do
    if test "$(docker inspect "$id" --format '{{index .Config.Labels "com.orqevia.qualification-run"}}')" != "$ORQEVIA_QUALIFICATION_RUN"; then
      return 1
    fi
  done
  # Stop only the run-owned detached preflight fixture on an early failure.
  if [[ -n "${model_cid:-}" ]] && docker container inspect "$model_cid" >/dev/null 2>&1; then
    if test "$(docker inspect "$model_cid" --format '{{index .Config.Labels "com.orqevia.qualification-run"}}')" != "$ORQEVIA_QUALIFICATION_RUN"; then
      return 1
    fi
    docker stop --timeout 1 "$model_cid" >/dev/null || return 1
    for _ in 1 2 3 4 5; do
      if ! docker container inspect "$model_cid" >/dev/null 2>&1; then break; fi
      sleep 1
    done
    if docker container inspect "$model_cid" >/dev/null 2>&1; then return 1; fi
  fi
  if owns "$ORQEVIA_CLOUD_DATA_VOLUME" && owns "$ORQEVIA_CLOUD_MODEL_VOLUME"; then
    compose down && docker volume rm "$ORQEVIA_CLOUD_DATA_VOLUME" "$ORQEVIA_CLOUD_MODEL_VOLUME"
  else
    for v in "$ORQEVIA_CLOUD_DATA_VOLUME" "$ORQEVIA_CLOUD_MODEL_VOLUME"; do
      if owns "$v"; then docker volume rm "$v"; fi
    done
  fi
  rm -f -- "$scratch/ci-only.yml" "$scratch/model-before.json" "$scratch/model-after.json"
  rmdir -- "$scratch"
}
test -z "$(docker ps -aq --filter "label=com.docker.compose.project=$project")"
for v in "$ORQEVIA_CLOUD_DATA_VOLUME" "$ORQEVIA_CLOUD_MODEL_VOLUME"; do
  if docker volume inspect "$v" >/dev/null 2>&1; then
    echo "Preexisting cloud fixture volume; refusing reuse" >&2
    exit 1
  fi
done
trap cleanup EXIT
for v in "$ORQEVIA_CLOUD_DATA_VOLUME" "$ORQEVIA_CLOUD_MODEL_VOLUME"; do
  docker volume create --label "com.orqevia.qualification-run=$ORQEVIA_QUALIFICATION_RUN" "$v" >/dev/null
done
test "$(compose config --services)" = backend
image_id="$(docker image inspect "$ORQEVIA_IMAGE" --format '{{.Id}}')"
test "$(docker image inspect "$ORQEVIA_IMAGE" --format '{{index .Config.Labels "org.opencontainers.image.revision"}}')" = "$ORQEVIA_RUNTIME_REVISION"
# Exercise the actual candidate Compose volume with only synthetic bytes.
# No model download, backend request, inference, or owner-volume access.
owns "$ORQEVIA_CLOUD_MODEL_VOLUME"
test -z "$(docker ps -aq --filter "volume=$ORQEVIA_CLOUD_MODEL_VOLUME")"
docker run --rm -i --network none --user 0:0 --read-only --cap-drop ALL --security-opt no-new-privileges \
  --mount "type=volume,source=$ORQEVIA_CLOUD_MODEL_VOLUME,target=/root/.ollama,volume-nocopy" \
  --entrypoint python "$image_id" - <<'PY'
import hashlib, json
from pathlib import Path
root = Path("/root/.ollama")
assert not any(root.iterdir())
(root / "synthetic-manifest").write_bytes(b"synthetic-model-identity-v1")
models = root / "models"
blobs = models / "blobs"
blobs.mkdir(parents=True)
manifests = models / "manifests"
manifests.mkdir()
config = b"orqevia-synthetic-config-v1"
def descriptor(data):
    return {"digest": "sha256:" + hashlib.sha256(data).hexdigest(), "size": len(data)}
def blob(data, actual):
    (blobs / descriptor(data)["digest"].replace(":", "-", 1)).write_bytes(actual)
blob(config, config)
for name, weights in (
    ("valid", b"orqevia-synthetic-weights-v1"),
    ("corrupt", b"orqevia-synthetic-corrupt-v1"),
):
    blob(weights, weights if name == "valid" else b"X" * len(weights))
    entry = descriptor(weights)
    raw = json.dumps({"schemaVersion": 2, "config": descriptor(config), "layers": [entry, entry]},
                     sort_keys=True, separators=(",", ":")).encode()
    (manifests / name).write_bytes(raw)
PY
test -z "$(docker ps -aq --filter "volume=$ORQEVIA_CLOUD_MODEL_VOLUME")"
compose --profile inference run --rm --no-deps --pull never -T --entrypoint python ollama - <<'PY' > evidence/model-store-mount.json
import errno, hashlib, json, os, socket
from pathlib import Path
root = Path("/root/.ollama")
manifest = root / "synthetic-manifest"
assert {name for _, name in socket.if_nameindex()} == {"lo"}
assert not Path("/var/run/docker.sock").exists()
assert os.statvfs(root).f_flag & os.ST_RDONLY
before = hashlib.sha256(manifest.read_bytes()).hexdigest()
assert manifest.read_bytes() == b"synthetic-model-identity-v1"
denials = []
for name, attempt in (
    ("create", lambda: (root / "new").touch(exist_ok=False)),
    ("replace", lambda: manifest.write_bytes(b"changed")),
    ("rename", lambda: manifest.rename(root / "renamed")),
    ("delete", manifest.unlink),
):
    try:
        attempt()
    except OSError as error:
        assert error.errno == errno.EROFS, (name, error.errno)
        denials.append(name)
    else:
        raise AssertionError("Unexpected writable model mount: " + name)
assert set(p.name for p in root.iterdir()) == {"synthetic-manifest", "models"}
assert hashlib.sha256(manifest.read_bytes()).hexdigest() == before
print(json.dumps({"scope": "SYNTHETIC_COMPOSE_MOUNT_ONLY", "sha256": before,
                  "write_denials": denials, "model_calls": 0,
                  "actual_ollama_identity": "UNVERIFIED"}))
PY
test -z "$(docker ps -aq --filter "volume=$ORQEVIA_CLOUD_MODEL_VOLUME")"
# Verify structured synthetic bytes under the same actual read-only mount.
# Source is streamed from the checked-out revision, not installed into the image.
# Trust anchors are fixed in this qualification source, not read from the volume.
owns "$ORQEVIA_CLOUD_MODEL_VOLUME"
# Reuse this preflight fixture with a bounded, detached lifetime so the CI
# host can independently inspect its actual image, generation and mount.
# The process is Python, never Ollama, and has no network.
model_cid="$(compose --profile inference run --rm -d --no-deps --pull never --entrypoint python ollama -c 'import time; time.sleep(90)')"
model_cid="$(docker inspect "$model_cid" --format '{{.Id}}')"
test "$(docker inspect "$model_cid" --format '{{index .Config.Labels "com.orqevia.qualification-run"}}')" = "$ORQEVIA_QUALIFICATION_RUN"
snapshot_model_fixture() {
  test "$(docker ps -aq --no-trunc --filter "volume=$ORQEVIA_CLOUD_MODEL_VOLUME")" = "$model_cid"
  docker inspect "$model_cid" | python3 -c '
import json, os, sys
c = json.load(sys.stdin)[0]
h, state = c["HostConfig"], c["State"]
assert c["Id"] == sys.argv[1] and c["Image"] == sys.argv[2]
assert c["Config"]["Labels"]["com.orqevia.qualification-run"] == os.environ["ORQEVIA_QUALIFICATION_RUN"]
assert state["Running"] is True and state["Pid"] > 0 and not state["OOMKilled"]
assert not state["Restarting"] and c["RestartCount"] == 0
assert h["NetworkMode"] == "none" and h["ReadonlyRootfs"] and not h["Privileged"]
assert "ALL" in h["CapDrop"] and not h["CapAdd"]
assert len(c["Mounts"]) == 1
m = c["Mounts"][0]
assert (m["Type"], m["Name"], m["Destination"], m["RW"]) == ("volume", os.environ["ORQEVIA_CLOUD_MODEL_VOLUME"], "/root/.ollama", False)
assert [v for v in c["Config"]["Env"] if v.startswith("OLLAMA_MODELS=")] == ["OLLAMA_MODELS=/root/.ollama/models"]
print(json.dumps({"container_id": c["Id"], "image_id": c["Image"], "pid": state["Pid"],
                  "started_at": state["StartedAt"], "restart_count": c["RestartCount"],
                  "volume": m["Name"], "model_path": "/root/.ollama/models",
                  "read_only": True, "network_mode": "none"}, sort_keys=True))
' "$model_cid" "$image_id"
}
snapshot_model_fixture > "$scratch/model-before.json"
docker exec -i "$model_cid" python -c '
import hashlib, json, os, socket, sys
from pathlib import Path
root = Path("/root/.ollama/models")
assert {name for _, name in socket.if_nameindex()} == {"lo"}
assert not Path("/var/run/docker.sock").exists()
assert os.statvfs(root).f_flag & os.ST_RDONLY
namespace = {"__name__": "offline_preflight"}
exec(compile(sys.stdin.read(), "verify_model_store.py", "exec"), namespace)
verify = namespace["verify"]
valid = "ccc5399830475dab77168dd483aa13936b077af6ec4856afc8a24bf11247ed21"
corrupt = "1e6c497b0a195bd85fe16bd4b9015c4180ecf18062d0de4e7fa2b63e858bc399"
receipt = verify(root, "manifests/valid", valid, max_total_bytes=55)
assert receipt == {"manifest_sha256": valid, "verified_unique_blobs": 2,
                   "verified_blob_bytes": 55, "scope": "OFFLINE_REFERENCED_BYTES_ONLY",
                   "execution_authority": False, "model_calls": 0}
bad = root / "blobs/sha256-715bdf4c166ffd0311fac7b59bb836b113c147f202087fd3a6184f0ddbf96a09"
assert hashlib.sha256((root / "manifests/corrupt").read_bytes()).hexdigest() == corrupt
assert bad.read_bytes() == b"X" * 28
assert hashlib.sha256(bad.read_bytes()).hexdigest() != bad.name[7:]
try:
    verify(root, "manifests/corrupt", corrupt, max_total_bytes=55)
except ValueError as exc:
    assert str(exc) == "file changed or digest mismatch"
else:
    raise AssertionError("Same-length corrupt blob was accepted")
assert verify(root, "manifests/valid", valid, max_total_bytes=55) == receipt
print(json.dumps({"scope": "SYNTHETIC_COMPOSE_REFERENCED_BYTES_ONLY",
                  "valid": receipt, "corrupt_blob_rejected": True,
                  "repeat_receipt_equal": True, "actual_ollama_identity": "UNVERIFIED"}))
' < scripts/verify_model_store.py > evidence/model-store-preflight.json
snapshot_model_fixture > "$scratch/model-after.json"
cmp "$scratch/model-before.json" "$scratch/model-after.json"
python3 - "$scratch/model-before.json" evidence/model-store-preflight.json <<'PY' > evidence/model-runtime-host-observation.json
import json, sys
from pathlib import Path
host = json.loads(Path(sys.argv[1]).read_text())
preflight = json.loads(Path(sys.argv[2]).read_text())
assert preflight["valid"]["manifest_sha256"] == "ccc5399830475dab77168dd483aa13936b077af6ec4856afc8a24bf11247ed21"
assert preflight["valid"]["model_calls"] == 0
print(json.dumps({"scope": "SYNTHETIC_HOST_INSPECTION_ONLY", "host_observation": host,
                  "preflight": preflight["valid"], "generation_unchanged_at_observations": True,
                  "actual_ollama_identity": "UNVERIFIED", "execution_authority": False,
                  "model_calls": 0}, sort_keys=True))
PY
test "$(docker inspect "$model_cid" --format '{{index .Config.Labels "com.orqevia.qualification-run"}}')" = "$ORQEVIA_QUALIFICATION_RUN"
docker stop --timeout 1 "$model_cid" >/dev/null
for _ in 1 2 3 4 5; do
  if ! docker container inspect "$model_cid" >/dev/null 2>&1; then break; fi
  sleep 1
done
test -z "$(docker ps -aq --filter "volume=$ORQEVIA_CLOUD_MODEL_VOLUME")"
model_cid=""
rm -f -- "$scratch/model-before.json" "$scratch/model-after.json"
# ARM64 already exercises native gateway recovery in the enclosing workflow.
# Reuse this mount probe without repeating the full cloud recovery workload.
if [[ "${1:-}" == "--model-mount-only" ]]; then
  exit 0
fi
launch() {
  compose up -d --no-deps --no-build --pull never backend
  cid="$(compose ps -q backend)"
  test -n "$cid"
  test "$(docker inspect "$cid" --format '{{.Image}}')" = "$image_id"
  test "$(docker inspect "$cid" --format '{{.HostConfig.NetworkMode}}')" = none
  test "$(compose ps --services --status running)" = backend
  docker exec -i "$cid" python - <<'PY'
import json, time, urllib.request
for _ in range(60):
    try:
        with urllib.request.urlopen("http://127.0.0.1:8000/health", timeout=2) as r:
            assert r.status == 200 and json.load(r) == {"ok": True}
        break
    except (OSError, ValueError):
        time.sleep(1)
else:
    raise SystemExit("Cloud candidate backend not ready")
PY
}
launch
docker exec -i "$cid" python - <<'PY' > evidence/cloud-candidate-recovery.json
import hashlib, json, urllib.request
base = "http://127.0.0.1:8000"
context = "cloud-candidate-fixture"
body = json.dumps({"objective":"Hash supplied text","context":context,
                   "capability":"responsibility.a02","deterministic_operation":"sha256"}).encode()
def fetch(path, data=None):
    headers = {"Origin":base,"Content-Type":"application/json"} if data else {}
    with urllib.request.urlopen(urllib.request.Request(base+path,data=data,headers=headers),timeout=10) as r:
        return r.status,r.read()
code, raw = fetch("/control/api/survival/status")
assert code == 200 and json.loads(raw)["local_model"] == "UNVERIFIED"
code, raw = fetch("/control/api/objectives",body)
assert code == 202
task = json.loads(raw)["id"]
code, raw = fetch("/control/api/objectives/"+task)
result = json.loads(raw)
assert code == 200 and result["state"] == "COMPLETED"
dispatch = result["steps"][0]["dispatch"]
assert dispatch["model_calls"] == 0
artifact = dispatch["artifact"]["artifact_id"]
code, raw = fetch("/control/api/artifacts/"+artifact)
assert code == 200 and hashlib.sha256(context.encode()).hexdigest().encode() in raw
print(json.dumps({"task":task,"artifact":artifact,"artifact_sha256":hashlib.sha256(raw).hexdigest(),
                  "model_calls":0,"scope":"synthetic Linux CI, CI-only network isolation"}))
PY
old_cid="$cid"
compose rm --stop --force backend
launch
test "$cid" != "$old_cid"
docker exec -i "$cid" python -c 'import sys,json,hashlib,urllib.request; receipt=json.load(sys.stdin); base="http://127.0.0.1:8000"; task=json.load(urllib.request.urlopen(base+"/control/api/objectives/"+receipt["task"],timeout=10)); assert task["state"]=="COMPLETED"; raw=urllib.request.urlopen(base+"/control/api/artifacts/"+receipt["artifact"],timeout=10).read(); assert hashlib.sha256(raw).hexdigest()==receipt["artifact_sha256"]; print("PASS: cloud candidate model-free execution and restart persistence")' < evidence/cloud-candidate-recovery.json | tee evidence/cloud-candidate-restart.txt
