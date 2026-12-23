"""Offline referenced model bytes verification; never grants execution authority."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import sys
from contextlib import contextmanager

HEX = re.compile(r"[0-9a-f]{64}")
COMPONENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
MAX_MANIFEST = 1024 * 1024
MAX_BLOBS = 256


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _invalid_constant(_):
    raise ValueError("nonfinite JSON")


@contextmanager
def _open_member(root, parts):
    fd = os.dup(root)
    try:
        for part in parts[:-1]:
            new = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = new
        member = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        try:
            if not stat.S_ISREG(os.fstat(member).st_mode):
                raise ValueError("not a regular file")
            yield member
        finally:
            os.close(member)
    finally:
        os.close(fd)


def _identity(st):
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def _read_verified(root, parts, digest, size=None, *, capture=False):
    with _open_member(root, parts) as fd:
        before = os.fstat(fd)
        if (size is not None and before.st_size != size) or (capture and before.st_size > MAX_MANIFEST):
            raise ValueError("file size mismatch or manifest too large")
        h = hashlib.sha256()
        chunks = []
        remaining = before.st_size
        while remaining:
            chunk = os.read(fd, min(remaining, 1024 * 1024))
            if not chunk:
                raise ValueError("truncated file")
            remaining -= len(chunk)
            h.update(chunk)
            if capture:
                chunks.append(chunk)
        if os.read(fd, 1) or _identity(before) != _identity(os.fstat(fd)) or h.hexdigest() != digest:
            raise ValueError("file changed or digest mismatch")
        return b"".join(chunks) if capture else before.st_size


def verify(root_path, manifest_path, expected_digest, *, max_total_bytes):
    """Check referenced bytes under a trusted, quiesced Linux model root."""
    if sys.platform != "linux":
        raise ValueError("Linux descriptor-relative verification required")
    if not isinstance(manifest_path, str) or not isinstance(expected_digest, str) or not HEX.fullmatch(expected_digest):
        raise ValueError("explicit manifest digest required")
    parts = manifest_path.split("/")
    if not 2 <= len(parts) <= 8 or parts[0] != "manifests" or any(not COMPONENT.fullmatch(p) for p in parts):
        raise ValueError("invalid relative manifest path")
    if type(max_total_bytes) is not int or max_total_bytes < 1:
        raise ValueError("explicit byte budget required")
    root = os.open(root_path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        raw = _read_verified(root, parts, expected_digest, capture=True)
        try:
            doc = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_invalid_constant)
        except RecursionError as exc:
            raise ValueError("manifest nesting exceeds parser limit") from exc
        if not isinstance(doc, dict) or type(doc.get("schemaVersion")) is not int or doc["schemaVersion"] != 2:
            raise ValueError("unsupported manifest")
        layers = doc.get("layers")
        if not isinstance(layers, list) or not 1 <= len(layers) < MAX_BLOBS:
            raise ValueError("invalid layer count")
        blobs = {}
        for item in [doc.get("config"), *layers]:
            if not isinstance(item, dict):
                raise ValueError("invalid descriptor")
            name, size = item.get("digest"), item.get("size")
            if (
                not isinstance(name, str)
                or not name.startswith("sha256:")
                or not HEX.fullmatch(name[7:])
                or type(size) is not int
                or size < 0
            ):
                raise ValueError("invalid digest or size")
            if name in blobs and blobs[name] != size:
                raise ValueError("conflicting descriptor size")
            blobs[name] = size
        total = sum(blobs.values())
        if total > max_total_bytes:
            raise ValueError("byte budget exceeded")
        for name, size in sorted(blobs.items()):
            _read_verified(root, ["blobs", "sha256-" + name[7:]], name[7:], size)
        # Re-read the manifest, but do not claim immutability after observation.
        _read_verified(root, parts, expected_digest, capture=True)
        return {
            "manifest_sha256": expected_digest,
            "verified_unique_blobs": len(blobs),
            "verified_blob_bytes": total,
            "scope": "OFFLINE_REFERENCED_BYTES_ONLY",
            "execution_authority": False,
            "model_calls": 0,
        }
    finally:
        os.close(root)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--max-total-bytes", required=True, type=int)
    args = parser.parse_args()
    try:
        receipt = verify(args.root, args.manifest, args.expected_sha256, max_total_bytes=args.max_total_bytes)
    except (OSError, ValueError):
        # Avoid disclosing private filesystem paths or untrusted manifest content.
        print("Model-store preflight rejected", file=sys.stderr)
        return 1
    print(json.dumps(receipt, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
