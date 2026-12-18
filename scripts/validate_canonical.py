"""Offline canonical manifest, registry, schema and secret-pattern checks."""
import hashlib,json,re,subprocess
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

_SECRET_PATTERNS = (
    ('private_key', rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----(?:\r?\n|\\n|\\r\\n)[A-Za-z0-9+/=]{32}'),
    # A credential prefix starts a token; the suffix of "task-UUID" does not.
    # Underscores, hyphens, path separators and punctuation can precede a key.
    ('openai_key', rb'(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{40,}'),
    ('github_token', rb'gh[pousr]_[A-Za-z0-9]{30,}'),
)

def secret_pattern_labels(raw):
    """Identify credential patterns without returning or logging their contents."""
    return tuple(label for label, pattern in _SECRET_PATTERNS if re.search(pattern, raw))

def component_hash_matches(path, expected):
    raw=path.read_bytes()
    lf=raw.replace(b'\r\n',b'\n')
    crlf=lf.replace(b'\n',b'\r\n')
    return any(hashlib.sha256(value).hexdigest()==expected for value in (raw,lf,crlf))

def validate():
    try:
        from .check_canonical_state import validate_source
    except ImportError:
        from check_canonical_state import validate_source
    source = validate_source(ROOT)
    manifest=json.loads((ROOT/'system.manifest.json').read_text())
    for item in manifest['components'].values():
        path=(ROOT/item['path']).resolve()
        if not (path.is_relative_to(ROOT)):
            raise AssertionError('Canonical validation failed')
        if not (component_hash_matches(path,item['sha256'])):
            raise AssertionError('Canonical validation failed')
    registry=json.loads((ROOT/'config/agent_registry.json').read_text())
    if not (registry['agents']):
        raise AssertionError('Canonical validation failed')
    if not (len({a['agent_id'] for a in registry['agents']})==len(registry['agents'])):
        raise AssertionError('Canonical validation failed')
    files=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard'],cwd=ROOT,text=True).splitlines()
    findings=[]
    for name in sorted(set(files)):
        path=ROOT/name
        if not path.is_file():continue
        raw=path.read_bytes()
        if path.suffix=='.py':compile(raw,str(path),'exec')
        if path.suffix=='.json':json.loads(raw)
        # Report paths only: never print matched secret material.
        if secret_pattern_labels(raw):findings.append(name)
    if not (not findings):
        raise AssertionError({'suspected_secret_paths':findings})
    for name in ('contracts/task-v1.schema.json','contracts/artifact-v1.schema.json',manifest['configuration_schemas']['registry']):
        schema=json.loads((ROOT/name).read_text())
        if not (schema['$schema']=='https://json-schema.org/draft/2020-12/schema'):
            raise AssertionError('Canonical validation failed')
        if not (schema['type']=='object' and isinstance(schema['properties'],dict)):
            raise AssertionError('Canonical validation failed')
        if not (isinstance(schema.get('required',[]),list)):
            raise AssertionError('Canonical validation failed')
    return {'status':'PASS','files_checked':len(set(files)),'registry_agents':source['registry_agents'],'schema_check':'JSON parsing and top-level contract invariants; not a full metaschema validator','secret_pattern_findings':0,'secret_scan_scope':'Private-key blocks and known provider/Git token patterns; human diff review still required'}
if __name__=='__main__':print(json.dumps(validate()))
