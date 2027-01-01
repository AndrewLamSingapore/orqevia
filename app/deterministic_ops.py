"""Explicit exact operations and content-addressed bounded cache; no model calls.

No inferred objectives or token-saving estimates. Retrieval always validates live
source bytes before reuse; this is not a second Registry/artifact store.
"""
from collections import OrderedDict
import hashlib
import json
import math
import sys
from threading import RLock
from .sink_guard import safe_local_path


MAX_JSON_DEPTH = 64


def _check_json_depth(value, depth=0):
    """Limit container nesting independently of Python decoder recursion behavior."""
    if isinstance(value, (dict, list)):
        if depth >= MAX_JSON_DEPTH:
            raise ValueError('JSON nesting exceeds operation limit')
        children = value.values() if isinstance(value, dict) else value
        for child in children:
            if isinstance(child, (dict, list)):
                _check_json_depth(child, depth + 1)


def parse_strict_json(content: bytes | str):
    """Preserve text decoding semantics and the existing bounded binary JSON contract."""
    if isinstance(content, str):
        if len(content) > 2_000_000 or len(content.encode("utf-8")) > 2_000_000:
            raise ValueError('Bounded text required')
    elif not isinstance(content, bytes) or len(content) > 2_000_000:
        raise ValueError('Bounded bytes required')
    return _decode_bounded_json(content)


def _decode_bounded_json(content):
    """Internal decoder; callers must enforce the byte and type bounds first."""
    def invalid_constant(value):
        raise ValueError('Non-finite JSON constant')
    def unique_object(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ValueError('Duplicate JSON key')
            value[key] = item
        return value
    def finite_float(token):
        value = float(token)
        if not math.isfinite(value):
            raise ValueError('Non-finite JSON number')
        return value
    try:
        value = json.loads(content, parse_constant=invalid_constant, parse_float=finite_float, object_pairs_hook=unique_object)
        _check_json_depth(value)
        return value
    except RecursionError:
        raise ValueError('JSON nesting exceeds interpreter limit') from None


def _validate_exact_input(operation, content):
    if not isinstance(operation, str) or operation not in {'sha256', 'json_format', 'json_validate'}:
        raise ValueError('Unsupported deterministic operation')
    if isinstance(content, str) and operation != 'sha256':
        if len(content) > 2_000_000:
            raise ValueError('Bounded text required')
        raw = content.encode('utf-8')
    else:
        if not isinstance(content, bytes):
            raise ValueError('Bounded bytes required')
        raw = content
    if len(raw) > 2_000_000:
        raise ValueError('Bounded input required')
    return raw


def _compute_validated_exact(operation, content):
    """Only called after _validate_exact_input; preserve text/binary decoding."""
    if operation == 'sha256':
        return hashlib.sha256(content).hexdigest()
    try:
        value = (_decode_bounded_json(content) if type(content) in (str, bytes)
                 else parse_strict_json(content))
        return True if operation == 'json_validate' else json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False)
    except RecursionError:
        raise ValueError('JSON nesting exceeds interpreter limit') from None


def execute_native(operation, content: bytes | str):
    """One-shot exact computation without allocating a cache or hashing JSON for a cache key."""
    _validate_exact_input(operation, content)
    return _compute_validated_exact(operation, content)


class DeterministicOps:
    VERSION = '1.0'
    MAX_CACHED_RESULT_BYTES = 4096

    def __init__(self, *, source_version, max_entries=128):
        if (not isinstance(source_version, str) or not source_version
                or type(max_entries) is not int or not 1 <= max_entries <= 1024):
            raise ValueError('Bounded cache and explicit source version required')
        self.source_version = source_version
        self.max_entries = max_entries
        self._cache = OrderedDict()
        self._lock = RLock()
        self.metrics = {'hits': 0, 'misses': 0, 'bypasses': 0, 'operations': 0, 'model_calls': 0}

    def execute(self, operation, content: bytes | str):
        if isinstance(operation, str) and operation == 'sha256':
            # SHA-256 already computes the cache key; retaining its output
            # cannot avoid digest work. Preserve serialized resource use.
            with self._lock:
                raw = _validate_exact_input(operation, content)
                result = _compute_validated_exact(operation, raw)
                self.metrics['operations'] += 1
                self.metrics['bypasses'] += 1
                return result
        with self._lock:
            return self._execute(operation, content)

    def _execute(self, operation, content: bytes | str):
        raw = _validate_exact_input(operation, content)
        # Binary JSON encoding detection and Unicode text parsing differ.
        mode = 'text' if isinstance(content, str) else 'binary'
        key = (self.VERSION, self.source_version, operation, mode, hashlib.sha256(raw).hexdigest())
        self.metrics['operations'] += 1
        if key in self._cache:
            self.metrics['hits'] += 1
            self._cache.move_to_end(key)
            return self._cache[key]
        self.metrics['misses'] += 1
        result = _compute_validated_exact(operation, content)
        # Large results remain valid outputs, but do not occupy the shared cache.
        # getsizeof bounds retained result objects, not total process RSS.
        if sys.getsizeof(result) <= self.MAX_CACHED_RESULT_BYTES:
            self._cache[key] = result
            while len(self._cache) > self.max_entries:
                self._cache.popitem(last=False)
        return result

    def retrieve_file(self, root, relative, *, expected_sha256=None):
        path = safe_local_path(root, relative)
        with path.open('rb') as stream:
            raw = stream.read(2_000_001)
        digest = self.execute('sha256', raw)
        if expected_sha256 is not None and digest != expected_sha256.lower():
            raise ValueError('Source integrity mismatch')
        return raw, digest

    def retrieve_artifact(self, factory, artifact_id):
        # The existing factory owns ID/path/hash validation; never cache stale receipts.
        return factory.retrieve(artifact_id)

    def validate_schema(self, value, fields):
        """Exact flat-object type schema, deliberately not full JSON Schema."""
        types = {'string': str, 'integer': int, 'number': (int, float),
                 'boolean': bool, 'array': list, 'object': dict, 'null': type(None)}
        if not isinstance(fields, dict) or any(t not in types for t in fields.values()):
            raise ValueError('Unsupported flat schema')
        if not isinstance(value, dict) or set(value) != set(fields):
            return False
        for key, kind in fields.items():
            if not isinstance(value[key], types[kind]) or (kind in {'integer', 'number'} and isinstance(value[key], bool)):
                return False
        json.dumps(value, allow_nan=False)
        return True

    def retrieve_registry(self):
        from .agent_registry import REGISTRY_PATH
        # Read canonical source freshly, rather than a cached alternate Registry.
        raw, digest = self.retrieve_file(REGISTRY_PATH.parent, REGISTRY_PATH.name)
        return json.loads(raw), digest
