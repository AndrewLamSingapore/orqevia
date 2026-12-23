"""Synthetic referenced-byte controls, not real Ollama/model qualification."""

import hashlib
import json
import os
import subprocess
import sys

import pytest

from scripts import verify_model_store as preflight

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux descriptor-relative opens required")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


@pytest.fixture
def store(tmp_path):
    root = tmp_path / "models"
    (root / "blobs").mkdir(parents=True)
    manifest = root / "manifests/registry.ollama.ai/library/fixture/latest"
    manifest.parent.mkdir(parents=True)
    content = [b"config-fixture", b"weight-fixture-not-real-weights"]
    descriptors = [{"digest": "sha256:" + sha(raw), "size": len(raw)} for raw in content]
    for raw in content:
        (root / "blobs" / ("sha256-" + sha(raw))).write_bytes(raw)
    doc = {"schemaVersion": 2, "config": descriptors[0], "layers": [descriptors[1], descriptors[1]]}
    manifest.write_text(json.dumps(doc), encoding="utf-8")
    return root, manifest, doc, content


def call(store, **kwargs):
    root, manifest, _, _ = store
    return preflight.verify(
        root,
        kwargs.pop("path", str(manifest.relative_to(root))),
        kwargs.pop("digest", sha(manifest.read_bytes())),
        max_total_bytes=kwargs.pop("budget", 10000),
    )


def test_valid(store):
    receipt = call(store)
    assert receipt["verified_unique_blobs"] == 2
    assert receipt["verified_blob_bytes"] == sum(map(len, store[3]))
    assert receipt["scope"] == "OFFLINE_REFERENCED_BYTES_ONLY"
    assert receipt["execution_authority"] is False and receipt["model_calls"] == 0


@pytest.mark.parametrize(
    "case",
    [
        "wrong_manifest",
        "changed_blob",
        "missing_blob",
        "symlink_blob",
        "symlink_dir",
        "traversal",
        "bad_digest",
        "bad_size",
        "conflict_size",
        "duplicate_key",
        "budget",
        "fifo",
        "nonfinite",
        "manifest_symlink",
        "schema",
        "oversized_manifest",
        "layer_limit",
        "deep_manifest",
    ],
)
def test_reject(store, case):
    root, manifest, doc, content = store
    blob = root / "blobs" / ("sha256-" + sha(content[1]))
    args = {}
    if case == "wrong_manifest":
        args["digest"] = "0" * 64
    elif case == "changed_blob":
        blob.write_bytes(b"x" * len(content[1]))
    elif case == "missing_blob":
        blob.unlink()
    elif case == "symlink_blob":
        outside = root.parent / "outside"
        outside.write_bytes(content[1])
        blob.unlink()
        blob.symlink_to(outside)
    elif case == "symlink_dir":
        outside = root.parent / "outside"
        (root / "blobs").rename(outside)
        (root / "blobs").symlink_to(outside, target_is_directory=True)
    elif case == "traversal":
        args["path"] = "manifests/../blobs/x"
    elif case == "bad_digest":
        doc["layers"][0]["digest"] = "sha256:../x"
    elif case == "bad_size":
        doc["layers"][0]["size"] = True
    elif case == "conflict_size":
        doc["layers"][1] = dict(doc["layers"][1], size=5)
    elif case == "duplicate_key":
        manifest.write_text('{"schemaVersion":2,"schemaVersion":2}', encoding="utf-8")
    elif case == "budget":
        args["budget"] = 1
    elif case == "fifo":
        blob.unlink()
        os.mkfifo(blob)
    elif case == "nonfinite":
        manifest.write_text('{"schemaVersion":2,"x":NaN}', encoding="utf-8")
    elif case == "manifest_symlink":
        outside = root.parent / "manifest"
        manifest.rename(outside)
        manifest.symlink_to(outside)
    elif case == "schema":
        doc["schemaVersion"] = 3
    elif case == "oversized_manifest":
        manifest.write_bytes(b"x" * (preflight.MAX_MANIFEST + 1))
    elif case == "layer_limit":
        doc["layers"] *= preflight.MAX_BLOBS
    elif case == "deep_manifest":
        manifest.write_text('{"x":' + "[" * 3000 + "0" + "]" * 3000 + "}", encoding="utf-8")
    if case in {"bad_digest", "bad_size", "conflict_size", "schema", "layer_limit"}:
        manifest.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises((ValueError, OSError)):
        call(store, **args)


def test_cli_requires_explicit_anchor_and_emits_no_authority(store):
    root, manifest, _, _ = store
    command = [
        sys.executable,
        preflight.__file__,
        "--root",
        str(root),
        "--manifest",
        str(manifest.relative_to(root)),
        "--max-total-bytes",
        "10000",
        "--expected-sha256",
    ]
    passed = subprocess.run(command + [sha(manifest.read_bytes())], capture_output=True, text=True, timeout=5)
    assert passed.returncode == 0 and json.loads(passed.stdout) == call(store)
    failed = subprocess.run(command + ["0" * 64], capture_output=True, text=True, timeout=5)
    assert failed.returncode == 1 and not failed.stdout
    assert str(root) not in failed.stderr
