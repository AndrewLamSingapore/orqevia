import hashlib
import pytest
from app.deterministic_ops import DeterministicOps


def test_file_digest_always_reads_current_bytes_without_cache(tmp_path):
    ops = DeterministicOps(source_version='a', max_entries=2)
    p = tmp_path/'evidence.json'
    p.write_bytes(b'{"a":1}')
    before = ops.retrieve_file(tmp_path, p.name)[1]
    assert ops.retrieve_file(tmp_path, p.name)[1] == before
    p.write_bytes(b'{"a":2}')
    assert ops.retrieve_file(tmp_path, p.name)[1] != before
    with pytest.raises(ValueError):
        ops.retrieve_file(tmp_path, p.name, expected_sha256=before)
    assert ops.metrics['bypasses'] == 4
    assert ops.metrics['operations'] == 4
    assert ops.metrics['hits'] == ops.metrics['misses'] == 0
    assert ops.metrics['model_calls'] == 0
    assert not ops._cache


def test_json_cache_source_version_invalidation_and_sha_bypass():
    ops = DeterministicOps(source_version='a', max_entries=1)
    assert ops.execute('json_validate', b'{}') is True
    for i in range(8):
        assert ops.execute('sha256', str(i).encode()) == hashlib.sha256(str(i).encode()).hexdigest()
    assert ops.execute('json_validate', b'{}') is True
    assert ops.metrics['hits'] == 1
    assert ops.metrics['bypasses'] == 8
    assert len(ops._cache) == 1
    ops.source_version = 'b'
    assert ops.execute('json_validate', b'{}') is True
    assert ops.metrics['misses'] == 2
    assert ops.metrics['operations'] == 11


def test_exact_ops_and_schema():
    ops = DeterministicOps(source_version='fixture')
    assert ops.execute('sha256', b'abc') == hashlib.sha256(b'abc').hexdigest()
    assert ops.execute('json_format', b'{"b":2,"a":1}') == '{\n  "a": 1,\n  "b": 2\n}'
    assert ops.validate_schema({'a': 2}, {'a': 'integer'})
    assert not ops.validate_schema({'a': True}, {'a': 'integer'})
    assert not ops.validate_schema({'a': 2, 'extra': 3}, {'a': 'integer'})
    with pytest.raises(ValueError): ops.execute('json_validate', b'{"a": NaN}')
    with pytest.raises(ValueError): ops.execute('json_validate', b'{"a":1,"a":2}')
    with pytest.raises(ValueError): ops.execute('shell', b'anything')


@pytest.mark.parametrize('path', ['../outside', '..\\outside', 'C:\\Windows\\x', '\\\\host\\share\\x', 'x:stream', '/etc/passwd'])
def test_path_escapes(tmp_path, path):
    with pytest.raises(ValueError): DeterministicOps(source_version='a').retrieve_file(tmp_path, path)


def test_artifact_tamper_is_not_cached(tmp_path):
    from app.artifact_factory import ArtifactFactory
    factory = ArtifactFactory(tmp_path)
    receipt = factory.create(kind='json', content='{}', task_id='t', creator='fixture', provenance='test')
    ops = DeterministicOps(source_version='a')
    assert ops.retrieve_artifact(factory, receipt['artifact_id'])[1] == b'{}'
    (tmp_path/receipt['artifact_id']/receipt['location']).write_bytes(b'changed')
    with pytest.raises(ValueError): ops.retrieve_artifact(factory, receipt['artifact_id'])


@pytest.mark.parametrize('operation', ['json_validate', 'json_format'])
@pytest.mark.parametrize('content', [b'{"n":1e999}', b'{"n":[-1e999]}'])
def test_exact_json_rejects_overflow(operation, content):
    ops = DeterministicOps(source_version='fixture')
    with pytest.raises(ValueError, match='Non-finite JSON number'):
        ops.execute(operation, content)


def test_sha256_uses_single_digest(monkeypatch):
    original = hashlib.sha256
    calls = []
    def counted(content):
        calls.append(content)
        return original(content)
    monkeypatch.setattr(hashlib, 'sha256', counted)
    ops = DeterministicOps(source_version='fixture')
    assert ops.execute('sha256', b'abc') == original(b'abc').hexdigest()
    from app.deterministic_ops import execute_native
    assert execute_native('sha256', b'abc') == original(b'abc').hexdigest()
    assert calls == [b'abc', b'abc']
    assert ops.metrics['bypasses'] == 1
    assert not ops._cache


def test_large_format_results_do_not_displace_small_cache_entries():
    import json
    import sys
    ops = DeterministicOps(source_version='fixture', max_entries=2)
    small = b'{"a":1}'
    large = json.dumps({'value': 'x' * 10000}).encode()
    expected = json.dumps(json.loads(large), sort_keys=True, indent=2, ensure_ascii=False)
    ops.execute('json_format', small)
    for _ in range(3):
        assert ops.execute('json_format', large) == expected
    assert len(ops._cache) == 1
    assert sum(sys.getsizeof(v) for v in ops._cache.values()) <= ops.MAX_CACHED_RESULT_BYTES
    assert ops.execute('json_format', small) == '{\n  "a": 1\n}'
    assert ops.metrics['hits'] == 1
    assert ops.metrics['misses'] == 4
    assert ops.metrics['model_calls'] == 0


@pytest.mark.parametrize('max_entries', [True, False, 1.5, '2', None, 0, 1025])
def test_cache_capacity_requires_bounded_integer(max_entries):
    with pytest.raises(ValueError, match='Bounded cache'):
        DeterministicOps(source_version='fixture', max_entries=max_entries)


@pytest.mark.parametrize('operation', [None, [], {}, 7])
def test_malformed_operation_is_rejected_without_cache_admission(operation):
    ops = DeterministicOps(source_version='fixture')
    with pytest.raises(ValueError, match='Unsupported deterministic operation'):
        ops.execute(operation, b'abc')
    assert ops.metrics['operations'] == 0
    assert not ops._cache


@pytest.mark.parametrize('operation', ['json_validate', 'json_format'])
def test_excessive_json_nesting_is_a_controlled_input_failure(operation):
    from app.deterministic_ops import MAX_JSON_DEPTH
    depth = MAX_JSON_DEPTH + 1
    content = b'[' * depth + b'0' + b']' * depth
    ops = DeterministicOps(source_version='fixture')
    with pytest.raises(ValueError, match='JSON nesting exceeds'):
        ops.execute(operation, content)
    assert not ops._cache
    assert ops.execute('json_validate', b'{}') is True


@pytest.mark.parametrize("prefix,suffix", [(b"[", b"]"), (b'{"x":', b"}")])
@pytest.mark.parametrize("operation", ["json_validate", "json_format"])
def test_portable_json_depth_boundary(prefix, suffix, operation):
    from app.deterministic_ops import MAX_JSON_DEPTH

    ops = DeterministicOps(source_version="fixture")
    for depth in (MAX_JSON_DEPTH - 1, MAX_JSON_DEPTH):
        result = ops.execute(operation, prefix * depth + b'0' + suffix * depth)
        assert result is True if operation == "json_validate" else isinstance(result, str)
    with pytest.raises(ValueError, match="JSON nesting exceeds operation limit"):
        ops.execute(operation, prefix * (MAX_JSON_DEPTH + 1) + b'0' + suffix * (MAX_JSON_DEPTH + 1))


def test_depth_limit_does_not_count_brackets_inside_strings():
    from app.deterministic_ops import parse_strict_json

    text = "[" * 100 + "}" * 100
    assert parse_strict_json(('"' + text + '"').encode()) == text


@pytest.mark.parametrize("operation,content", [
    ("sha256", b"abc"),
    ("json_validate", b'{"ok":true}'),
    ("json_format", '{"b":2,"a":"中文"}'.encode()),
])
def test_stateless_and_cached_exact_results_match(operation, content):
    from app.deterministic_ops import execute_native

    assert execute_native(operation, content) == DeterministicOps(source_version="fixture").execute(operation, content)


@pytest.mark.parametrize("operation,content", [
    (None, b"abc"),
    ("json_validate", b'{"a":1,"a":2}'),
    ("json_format", b'{"n":1e999}'),
    ("sha256", b"x" * 2_000_001),
    ("sha256", "abc"),
])
def test_stateless_exact_rejects_same_invalid_inputs(operation, content):
    from app.deterministic_ops import execute_native

    with pytest.raises(ValueError):
        execute_native(operation, content)
    with pytest.raises(ValueError):
        DeterministicOps(source_version="fixture").execute(operation, content)


@pytest.mark.parametrize("text", ['[\x001\x00]\x00', '\ufeff{"a":1}', '[\x00\x00\x001\x00\x00\x00]\x00\x00\x00'])
def test_strict_json_text_never_reinterprets_encoding(text):
    from app.deterministic_ops import parse_strict_json
    with pytest.raises(ValueError):
        parse_strict_json(text)
    assert parse_strict_json(r'"\u0000"') == "\x00"


def test_strict_binary_json_preserves_existing_encoding_contract():
    from app.deterministic_ops import parse_strict_json
    for encoding in ("utf-8-sig", "utf-16", "utf-32"):
        assert parse_strict_json('[1]'.encode(encoding)) == [1]


@pytest.mark.parametrize("operation", ["json_validate", "json_format"])
@pytest.mark.parametrize("text", ['[\x001\x00]\x00', '\ufeff{"a":1}', '[\x00\x00\x001\x00\x00\x00]\x00\x00\x00'])
def test_binary_cache_hits_cannot_authorize_malformed_unicode_json(operation, text):
    from app.deterministic_ops import execute_native

    ops = DeterministicOps(source_version="fixture")
    raw = text.encode("utf-8")
    expected = execute_native(operation, raw)
    assert ops.execute(operation, raw) == expected
    with pytest.raises(ValueError):
        ops.execute(operation, text)
    with pytest.raises(ValueError):
        execute_native(operation, text)
    assert len(ops._cache) == 1
    assert ops.execute(operation, raw) == expected
    assert ops.metrics["hits"] == 1


def test_valid_unicode_json_reuses_only_matching_text_cache():
    from app.deterministic_ops import execute_native

    ops = DeterministicOps(source_version="fixture")
    text = '{"text":"中文","escaped":"\\u0000"}'
    expected = execute_native("json_format", text)
    assert ops.execute("json_format", text) == expected
    assert ops.execute("json_format", text.encode("utf-8")) == expected
    assert ops.metrics["hits"] == 0
    assert ops.execute("json_format", text) == expected
    assert ops.metrics["hits"] == 1


@pytest.mark.parametrize("operation", ["json_validate", "json_format"])
@pytest.mark.parametrize("content,expected_text", [
    ('{"z":1,"a":"中文"}', '{\n  "a": "中文",\n  "z": 1\n}'),
    ('{"z":1,"a":"中文"}'.encode("utf-16"), '{\n  "a": "中文",\n  "z": 1\n}'),
    ('{"z":1,"a":"中文"}'.encode("utf-32"), '{\n  "a": "中文",\n  "z": 1\n}'),
])
def test_exact_decoder_keeps_text_and_binary_contract(operation, content, expected_text):
    from app.deterministic_ops import execute_native

    expected = True if operation == "json_validate" else expected_text
    ops = DeterministicOps(source_version="fixture", max_entries=1)
    assert execute_native(operation, content) == expected
    assert ops.execute(operation, content) == expected
    assert ops.execute(operation, content) == expected
    assert ops.metrics["hits"] == 1


@pytest.mark.parametrize("operation", ["json_validate", "json_format"])
def test_exact_decoder_preserves_utf8_byte_budget(operation):
    from app.deterministic_ops import execute_native, parse_strict_json

    body = '"' + "中" * 666_666 + '"'
    assert len(body.encode("utf-8")) == 2_000_000
    ops = DeterministicOps(source_version="fixture")
    for content in (body, body.encode("utf-8")):
        expected = True if operation == "json_validate" else body
        assert execute_native(operation, content) == expected
        assert ops.execute(operation, content) == expected
    before = dict(ops.metrics)
    for oversized in (body + " ", (body + " ").encode("utf-8")):
        with pytest.raises(ValueError, match="Bounded input required"):
            execute_native(operation, oversized)
        with pytest.raises(ValueError, match="Bounded input required"):
            ops.execute(operation, oversized)
        with pytest.raises(ValueError, match="Bounded"):
            parse_strict_json(oversized)
    assert ops.metrics == before


def test_public_strict_decoder_retains_independent_bounds():
    from app.deterministic_ops import parse_strict_json

    with pytest.raises(ValueError, match="Bounded text required"):
        parse_strict_json(" " * 2_000_001)
    with pytest.raises(ValueError, match="Bounded bytes required"):
        parse_strict_json(b" " * 2_000_001)
    with pytest.raises(ValueError, match="Duplicate JSON key"):
        parse_strict_json('{"nested":{"x":1,"x":2}}')
