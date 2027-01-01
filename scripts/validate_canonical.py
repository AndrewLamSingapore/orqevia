"""Offline canonical manifest, registry, schema and secret-pattern checks."""
import json,re,subprocess,sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
if __package__ in (None, ''):
    sys.path.insert(0, str(ROOT))

from app.atomic_json import canonical_json, reject_duplicate_keys


def validate_json(raw):
    """Check unambiguous, finite JSON without rewriting retained source bytes."""
    value = json.loads(raw, object_pairs_hook=reject_duplicate_keys)
    canonical_json(value)  # Reject NaN, Infinity and overflowing exponents.
    return value


_SECRET_PATTERNS = (
    ('private_key', rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----(?:\r?\n|\\n|\\r\\n)[A-Za-z0-9+/=]{32}'),
    # A credential prefix starts a token; the suffix of "task-UUID" does not.
    # Underscores, hyphens, path separators and punctuation can precede a key.
    ('openai_key', rb'(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{40,}'),
    ('github_token', rb'gh[pousr]_[A-Za-z0-9]{30,}'),
    ('github_fine_grained', rb'(?<![A-Za-z0-9])github_pat_[A-Za-z0-9_]{60,}'),
    ('hf_access_token', rb'(?<![A-Za-z0-9])hf_[A-Za-z0-9]{30,}'),
    ('aws_access_key_id', rb'(?<![A-Z0-9])(?:AKIA|ASIA)[A-Z0-9]{16}(?![A-Z0-9])'),
    ('google_api_key', rb'(?<![A-Za-z0-9])AIza[A-Za-z0-9_-]{35}(?![A-Za-z0-9_-])'),
    ('slack_token', rb'(?<![A-Za-z0-9])xox[baprs]-[A-Za-z0-9-]{20,}'),
    ('anthropic_key', rb'(?<![A-Za-z0-9])sk-ant-[A-Za-z0-9_-]{30,}'),
    ('stripe_live_key', rb'(?<![A-Za-z0-9])(?:sk|rk)_live_[A-Za-z0-9]{20,}'),
)

def secret_pattern_labels(raw):
    """Identify credential patterns without returning or logging their contents."""
    return tuple(label for label, pattern in _SECRET_PATTERNS if re.search(pattern, raw))

def validate():
    try:
        from .check_canonical_state import validate_source
    except ImportError:
        from check_canonical_state import validate_source
    # The owning validator checks component integrity and registry ownership once.
    source = validate_source(ROOT)
    manifest=json.loads((ROOT/'system.manifest.json').read_text())
    files=subprocess.check_output(['git','ls-files','-z','--cached','--others','--exclude-standard'],cwd=ROOT).decode('utf-8').split('\0')
    files=[name for name in files if name]
    findings=[]
    json_findings=[]
    json_checked=0
    for name in sorted(set(files)):
        path=ROOT/name
        if not path.is_file():continue
        raw=path.read_bytes()
        if path.suffix=='.py':compile(raw,str(path),'exec')
        if path.suffix.lower() in ('.json', '.webmanifest', '.geojson'):
            json_checked += 1
            try:
                validate_json(raw)
            except (ValueError, UnicodeError, RecursionError):
                # Decoder messages can contain source values; report paths only.
                json_findings.append(name)
        # Report paths only: never print matched secret material.
        if secret_pattern_labels(raw):findings.append(name)
    if not (not findings):
        raise AssertionError({'suspected_secret_paths':findings})
    if json_findings:
        raise AssertionError({'invalid_json_paths':json_findings})
    for name in ('contracts/task-v1.schema.json','contracts/artifact-v1.schema.json',manifest['configuration_schemas']['registry']):
        schema=json.loads((ROOT/name).read_text())
        if not (schema['$schema']=='https://json-schema.org/draft/2020-12/schema'):
            raise AssertionError('Canonical validation failed')
        if not (schema['type']=='object' and isinstance(schema['properties'],dict)):
            raise AssertionError('Canonical validation failed')
        if not (isinstance(schema.get('required',[]),list)):
            raise AssertionError('Canonical validation failed')
    return {'status':'PASS','files_checked':len(set(files)),'json_files_checked':json_checked,'registry_agents':source['registry_agents'],'schema_check':'JSON parsing and top-level contract invariants; not a full metaschema validator','secret_pattern_findings':0,'secret_scan_scope':'Private-key blocks and known provider/Git token patterns; human diff review still required'}
if __name__=='__main__':print(json.dumps(validate()))
