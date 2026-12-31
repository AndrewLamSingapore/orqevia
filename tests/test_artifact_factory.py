import json
import pytest
from app.artifact_factory import ArtifactFactory


@pytest.mark.parametrize('kind,content',[('python','def add(a,b):\n    return a+b\n'),('json','{"result":42}'),('csv','name,value\na,42\n'),('markdown','# Findings\n\nEvidence recorded.\n')])
def test_real_durable_artifact_roundtrip(tmp_path,kind,content):
    factory=ArtifactFactory(tmp_path/'artifacts')
    result=factory.create(kind=kind,content=content,task_id='task',creator='a17',provenance='isolated acceptance')
    metadata,raw=factory.retrieve(result['artifact_id'])
    assert raw.decode()==content and metadata['delivery_state']=='AVAILABLE'
    path=factory.root/result['artifact_id']/metadata['location']
    path.write_bytes(b'changed')
    with pytest.raises(ValueError,match='integrity'):factory.retrieve(result['artifact_id'])


def test_traversal_invalid_structure_and_credentials_rejected(tmp_path):
    factory=ArtifactFactory(tmp_path)
    for artifact_id in ['../escape','/absolute','x'*32]:
        with pytest.raises(ValueError):factory.retrieve(artifact_id)
    for kind,content in [('json','{broken'),('python','def incomplete('),('markdown','password=secret')]:
        with pytest.raises((ValueError,SyntaxError)):
            factory.create(kind=kind,content=content,task_id='t',creator='a17',provenance='negative test')


@pytest.mark.parametrize('field,value',[('artifact_id','0'*32),('bytes',True),('bytes',-1),('bytes',2_000_001),('bytes',1)])
def test_retrieval_rejects_inconsistent_delivery_metadata(tmp_path,field,value):
    factory=ArtifactFactory(tmp_path/'artifacts')
    receipt=factory.create(kind='json',content='{"result":42}',task_id='task',creator='a17',provenance='fixture')
    path=factory.root/receipt['artifact_id']/'metadata.json'
    metadata=json.loads(path.read_text())
    metadata[field]=value
    path.write_text(json.dumps(metadata))
    with pytest.raises(ValueError):factory.retrieve(receipt['artifact_id'])


def test_retrieval_rejects_redirected_metadata(tmp_path):
    factory=ArtifactFactory(tmp_path/'artifacts')
    receipt=factory.create(kind='json',content='{"result":42}',task_id='task',creator='a17',provenance='fixture')
    path=factory.root/receipt['artifact_id']/'metadata.json'
    external=tmp_path/'other.json'
    external.write_bytes(path.read_bytes())
    path.unlink()
    try:path.symlink_to(external)
    except (OSError,NotImplementedError):pytest.skip('Symbolic link creation unavailable')
    with pytest.raises(ValueError,match='metadata path'):factory.retrieve(receipt['artifact_id'])


@pytest.mark.parametrize('content', ['{"x":1,"x":2}', '{"x":NaN}', '{"x":Infinity}', '{"x":1e10000}'])
def test_json_artifact_rejects_ambiguous_or_nonfinite_structure(tmp_path, content):
    factory = ArtifactFactory(tmp_path / 'artifacts')
    with pytest.raises(ValueError):
        factory.create(kind='json', content=content, task_id='task', creator='a17', provenance='fixture')
    assert not list(factory.root.iterdir())


@pytest.mark.parametrize('kind', ['unknown', None, []])
def test_corrupt_metadata_type_is_controlled_validation_failure(tmp_path, kind):
    factory = ArtifactFactory(tmp_path / 'artifacts')
    receipt = factory.create(kind='json', content='{"result":42}', task_id='task', creator='a17', provenance='fixture')
    path = factory.root / receipt['artifact_id'] / 'metadata.json'
    metadata = json.loads(path.read_text())
    metadata['type'] = kind
    path.write_text(json.dumps(metadata))
    with pytest.raises(ValueError, match='type'):
        factory.retrieve(receipt['artifact_id'])


def test_strict_json_artifacts_preserve_large_valid_bytes(tmp_path):
    factory = ArtifactFactory(tmp_path / 'artifacts')
    content = json.dumps({'payload': 'a' * 100_000, 'finite': 1.25}, indent=2)
    receipt = factory.create(kind='json', content=content, task_id='task', creator='a17', provenance='fixture')
    assert factory.retrieve(receipt['artifact_id'])[1] == content.encode()


@pytest.mark.parametrize('missing', ['type', 'location', 'sha256'])
def test_missing_delivery_metadata_is_controlled_failure(tmp_path, missing):
    factory = ArtifactFactory(tmp_path / 'artifacts')
    receipt = factory.create(kind='json', content='{"result":42}', task_id='task', creator='a17', provenance='fixture')
    path = factory.root / receipt['artifact_id'] / 'metadata.json'
    metadata = json.loads(path.read_text())
    del metadata[missing]
    path.write_text(json.dumps(metadata))
    with pytest.raises(ValueError):
        factory.retrieve(receipt['artifact_id'])
