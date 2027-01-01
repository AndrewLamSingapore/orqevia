"""Shared deterministic file digests, JSON serialization and durable atomic file writes."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import uuid
from typing import Any


def file_sha256(path: Path) -> str:
    """Hash current file bytes without caching; propagate filesystem errors."""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def canonical_json(value: Any) -> str:
    """Stable UTF-8-ready JSON text; reject non-finite values."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def ascii_canonical_json(value: Any) -> str:
    """Stable ASCII-escaped JSON text for existing wire and signed formats."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def ascii_json_digest(value: Any) -> str:
    """SHA-256 for the existing sorted, compact, ASCII-escaped JSON wire format."""
    return hashlib.sha256(ascii_canonical_json(value).encode("ascii")).hexdigest()


def reject_duplicate_keys(pairs):
    """Reject ambiguous object keys at every depth when used as object_pairs_hook."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def write_json(path, payload, **options):
    target=Path(path)
    target.parent.mkdir(parents=True,exist_ok=True)
    descriptor,name=tempfile.mkstemp(prefix='.'+target.name+'.',suffix='.pending',dir=target.parent)
    try:
        with os.fdopen(descriptor,'w',encoding='utf-8') as stream:
            json.dump(payload,stream,**options)
            stream.flush();os.fsync(stream.fileno())
        os.replace(name,target)
    finally:
        if os.path.exists(name):os.unlink(name)


def atomic_write_bytes(path: Path, raw: bytes) -> None:
    """Publish complete bytes atomically, preserving the previous target on failure."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name("." + path.name + "." + uuid.uuid4().hex + ".pending")
    # Use exclusive creation and clean up only a file this invocation owns.
    created = False
    try:
        with temporary.open("xb") as stream:
            created = True
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if created:
            temporary.unlink(missing_ok=True)
