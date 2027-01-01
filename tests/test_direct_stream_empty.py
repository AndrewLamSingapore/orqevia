import asyncio
from types import SimpleNamespace
from unittest.mock import patch
import httpx
import pytest
from app.direct_stream import infer


@pytest.mark.parametrize('content,ok', [('{"ok":true}',True),
    ('```json\n{"ok":true}\n```',False), ('[]',False),
    ('{"ok":true,"ok":false}',False), ('{"value":NaN}',False),
    ('{"value":1e400}',False), ('not json',False),
    pytest.param('{"nested":' + '[' * 20000 + '0' + ']' * 20000 + '}',False, id='nested-recursion')])
def test_strict_json_is_requested_and_invalid_outputs_are_not_completed(content,ok,monkeypatch,tmp_path):
    import json
    for name in ('ORQEVIA_LOCAL_ADMISSION_MODE','ORQEVIA_BACKEND_MEMORY_RECEIPT',
                 'ORQEVIA_MEASURED_COMPUTE_PROFILE','ORQEVIA_MEASURED_COMPUTE_PROFILE_SHA256',
                 'ORQEVIA_SSD_THERMAL_ENFORCE'):
        monkeypatch.delenv(name,raising=False)
    monkeypatch.setenv('ORQEVIA_COMPUTE_QUEUE_DB',str(tmp_path/'queue.db'))
    requests=[]
    def reply(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200,text=json.dumps({'done':True,'message':{'content':content}})+'\n')
    client=httpx.AsyncClient(transport=httpx.MockTransport(reply))
    with patch('app.direct_stream.httpx.AsyncClient',return_value=client):
        call=infer({'timeout_seconds':5,'prompt':'fixture','ram_mb':1024,'response_format':'strict_json'},
            SimpleNamespace(model='gemma3:1b'),settings=SimpleNamespace(ollama_base_url='http://fixture',
            keep_alive=0,context_tokens=128,max_output_tokens=8),capacity=lambda _:None,options=lambda:{})
        result=asyncio.run(call)
        assert result['result']==content
        if ok:
            assert 'error' not in result
        else:
            assert result['error']=='STRICT_JSON_CONTRACT_FAILED'
            assert result['retryable'] is False
    assert len(requests)==1 and requests[0]['format']=='json'


@pytest.mark.parametrize('content,ok',[('',False),('verified fixture',True)])
def test_completion_marker_requires_actual_text(content,ok,monkeypatch,tmp_path):
    import json
    for name in ('ORQEVIA_LOCAL_ADMISSION_MODE', 'ORQEVIA_BACKEND_MEMORY_RECEIPT',
                 'ORQEVIA_MEASURED_COMPUTE_PROFILE', 'ORQEVIA_MEASURED_COMPUTE_PROFILE_SHA256',
                 'ORQEVIA_SSD_THERMAL_ENFORCE'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv('ORQEVIA_COMPUTE_QUEUE_DB',str(tmp_path/'queue.db'))
    def reply(request):
        assert 'format' not in json.loads(request.content)
        return httpx.Response(200,text=json.dumps({
            'done':True,'message':{'content':content},'prompt_eval_count':2,'eval_count':3})+'\n')
    transport=httpx.MockTransport(reply)
    client=httpx.AsyncClient(transport=transport)
    with patch('app.direct_stream.httpx.AsyncClient',return_value=client):
        call=infer({'timeout_seconds':5,'prompt':'fixture','ram_mb':1024},SimpleNamespace(model='gemma3:1b'),
            settings=SimpleNamespace(ollama_base_url='http://fixture',keep_alive=0,context_tokens=128,max_output_tokens=8),capacity=lambda _:None,options=lambda:{})
        if ok:assert asyncio.run(call)['result']==content
        else:
            with pytest.raises(RuntimeError,match='Incomplete or empty'):asyncio.run(call)


def test_direct_stream_allows_model_without_admission_gate(monkeypatch,tmp_path):
    import json
    for name in ('ORQEVIA_BACKEND_MEMORY_RECEIPT', 'ORQEVIA_MEASURED_COMPUTE_PROFILE',
                 'ORQEVIA_MEASURED_COMPUTE_PROFILE_SHA256', 'ORQEVIA_SSD_THERMAL_ENFORCE'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv('ORQEVIA_COMPUTE_QUEUE_DB', str(tmp_path / 'queue.db'))
    def reply(request):
        return httpx.Response(200, text=json.dumps({'done': True, 'message': {'content': 'ok'}}) + '\n')
    client = httpx.AsyncClient(transport=httpx.MockTransport(reply))
    with patch('app.direct_stream.httpx.AsyncClient', return_value=client):
        result = asyncio.run(infer({'timeout_seconds':5,'prompt':'fixture','ram_mb':1024},
                                   SimpleNamespace(model='fixture:14b'),
                                   settings=SimpleNamespace(ollama_base_url='http://fixture',keep_alive=0,
                                                            context_tokens=128,max_output_tokens=8),
                                   capacity=lambda _:None,options=lambda:{}))
        assert result['result'] == 'ok'


@pytest.mark.parametrize("embedding", [False, True])
def test_transport_digest_binds_exact_bytes_before_dispatch_and_completion(embedding):
    import hashlib
    import json
    from app.direct_stream import inference_request

    settings = SimpleNamespace(
        ollama_base_url="http://fixture", keep_alive=0, context_tokens=128, max_output_tokens=8
    )
    provider = SimpleNamespace(model="fixture", name="ollama-embedding" if embedding else "ollama-fast")
    job = {"timeout_seconds": 5, "prompt": "武汉 fixture"}
    if not embedding:
        job.update(response_format="strict_json", response_schema_order="declared",
                   response_schema={"type": "object", "properties": {"z": {"type": "string"}, "a": {"type": "string"}}})
    payload, _, canonical_receipt = inference_request(job, provider, settings=settings, options=lambda: {})
    route = "/api/embeddings" if embedding else "/api/chat"
    legacy_body = httpx.Request("POST", settings.ollama_base_url + route, json=payload).content
    expected = {
        "route": route,
        "request_payload_sha256": canonical_receipt["request_payload_sha256"],
        "request_wire_sha256": hashlib.sha256(legacy_body).hexdigest(),
    }
    events = []

    def dispatch(binding):
        assert binding == expected
        events.append("dispatch")
        return True

    def reply(request):
        assert events == ["dispatch"]
        assert request.url.path == route
        assert request.content == legacy_body
        assert request.headers["content-type"] == "application/json"
        events.append("wire")
        if embedding:
            return httpx.Response(200, json={"embedding": [0.1, 0.2]})
        assert list(json.loads(request.content)["format"]["properties"]) == ["z", "a"]
        return httpx.Response(200, text=json.dumps({"done": True, "message": {"content": "{}"}}) + "\n")

    def completion(binding):
        assert binding == expected
        events.append("completion")

    client = httpx.AsyncClient(transport=httpx.MockTransport(reply))
    with patch("app.direct_stream.httpx.AsyncClient", return_value=client):
        result = asyncio.run(infer(job, provider, settings=settings, capacity=lambda _: None,
                                   options=lambda: {}, dispatch=dispatch, completion=completion))
    assert events == ["dispatch", "wire", "completion"]
    assert result["inference_receipt"] == {**canonical_receipt, "request_wire_sha256": expected["request_wire_sha256"]}


def test_declared_field_order_has_distinct_wire_identity():
    import hashlib
    from app.direct_stream import inference_request, _wire_body

    settings = SimpleNamespace(keep_alive=0, context_tokens=128, max_output_tokens=8)
    provider = SimpleNamespace(model="fixture", name="ollama-fast")
    base = {"prompt": "fixture", "response_format": "strict_json", "response_schema_order": "declared"}
    receipts = []
    for names in (("z", "a"), ("a", "z")):
        job = {**base, "response_schema": {"type": "object", "properties": {key: {"type": "string"} for key in names}}}
        payload, _, receipt = inference_request(job, provider, settings=settings, options=lambda: {})
        receipts.append((receipt["request_payload_sha256"], hashlib.sha256(_wire_body(payload)).hexdigest()))
    assert receipts[0][0] == receipts[1][0]
    assert receipts[0][1] != receipts[1][1]


@pytest.mark.parametrize("payload,valid", [
    ({"embedding": [True, False]}, False),
    ({"embedding": ["0.1", "0.2"]}, False),
    ({"embedding": [0, 0]}, False),
    ({"embedding": [1.5e308, 1.5e308]}, False),
    ({"embedding": []}, False),
    ({"embedding": "invalid", "embeddings": [[0.1, 0.2]]}, False),
    ({"embeddings": [[0.1, 0.2], [0.3, 0.4]]}, False),
    ([], False),
    ({"embedding": [0.1, 0.2]}, True),
    ({"embeddings": [[0.1, 0.2]]}, True),
])
def test_queued_embedding_validates_single_numeric_nonzero_vector(payload, valid):
    import json

    completions = []
    client = httpx.AsyncClient(transport=httpx.MockTransport(
        lambda _: httpx.Response(200, json=payload)))
    with patch("app.direct_stream.httpx.AsyncClient", return_value=client):
        call = infer({"timeout_seconds": 5, "prompt": "fixture"},
                     SimpleNamespace(model="fixture", name="ollama-embedding"),
                     settings=SimpleNamespace(ollama_base_url="http://fixture", keep_alive=0,
                                              context_tokens=128, max_output_tokens=8),
                     capacity=lambda _: None, options=lambda: {},
                     completion=completions.append)
        if valid:
            result = asyncio.run(call)
            assert json.loads(result["result"]) == {"embedding": [0.1, 0.2], "dimensions": 2}
        else:
            with pytest.raises(RuntimeError, match="embedding"):
                asyncio.run(call)
    assert len(completions) == int(valid)


def test_direct_stream_preserves_unknown_provider_measurements(monkeypatch, tmp_path):
    import json
    for name in ('ORQEVIA_LOCAL_ADMISSION_MODE', 'ORQEVIA_BACKEND_MEMORY_RECEIPT',
                 'ORQEVIA_MEASURED_COMPUTE_PROFILE', 'ORQEVIA_MEASURED_COMPUTE_PROFILE_SHA256',
                 'ORQEVIA_SSD_THERMAL_ENFORCE', 'ORQEVIA_RESOURCE_GUARDIAN_PROFILE'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv('ORQEVIA_COMPUTE_QUEUE_DB', str(tmp_path / 'queue.db'))
    def reply(request):
        return httpx.Response(200, text=json.dumps({
            'done': True, 'message': {'content': 'verified fixture'},
            'prompt_eval_count': True, 'eval_count': 3.9,
            'load_duration': '9', 'eval_duration': 2**63,
        }) + '\n')
    client = httpx.AsyncClient(transport=httpx.MockTransport(reply))
    with patch('app.direct_stream.httpx.AsyncClient', return_value=client):
        result = asyncio.run(infer(
            {'timeout_seconds': 5, 'prompt': 'fixture', 'ram_mb': 1024},
            SimpleNamespace(model='gemma3:1b'),
            settings=SimpleNamespace(ollama_base_url='http://fixture', keep_alive=0,
                                     context_tokens=128, max_output_tokens=8),
            capacity=lambda _: None, options=lambda: {}))
    assert result['result'] == 'verified fixture'
    for field in ('input_tokens', 'output_tokens', 'model_load_ns', 'inference_ns'):
        assert result[field] is None
    assert result['actual_cost_usd'] == 0
