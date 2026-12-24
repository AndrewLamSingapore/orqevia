"""Shared deterministic JSON serialization and durable atomic file writes."""
import json
import os
from pathlib import Path
import tempfile
from typing import Any


def canonical_json(value: Any) -> str:
    """Stable UTF-8-ready JSON text; reject non-finite values."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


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
