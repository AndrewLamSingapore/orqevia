import hashlib
import json
import os
import shutil
import subprocess
import sys
import uuid

import pytest

from app.scaffolding import (
    SCAFFOLD_VERSION,
    ScaffoldError,
    ScaffoldResult,
    ScaffoldingEngine,
    generate_agent,
    generate_geospatial_app,
    generate_gods_eye_adapter,
    generate_infrastructure,
    generate_knowledge_app,
    generate_project,
    generate_skill,
    generate_verification,
    materialize,
    plan_repair,
    scan_secrets,
    validate_spec,
)


def test_project_generation_and_materialization(tmp_path):
    result = generate_project({"name": "Demo App", "port": 8080})
    assert result.kind == "project"
    assert "backend/app.py" in result.files
    assert "frontend/index.html" in result.files
    assert "frontend/app.js" not in result.files  # Unreferenced logging-only placeholder.
    assert "backend/db/migrations/0001_init.sql" in result.files
    assert "deploy/Dockerfile" in result.files

    written = materialize(result, str(tmp_path / "demo"))
    assert len(written) == len(result.files)
    app_cfg = json.loads((tmp_path / "demo" / "config" / "app.json").read_text())
    assert app_cfg["port"] == 8080
    assert app_cfg["scaffold"]["engine"] == "orqevia.scaffolding"


def test_agent_defaults_are_fail_closed(tmp_path):
    result = generate_agent(
        {
            "agent_id": "a99",
            "name": "Builder",
            "role": "implementation",
            "capabilities": ["implement"],
            "tools": ["editor"],
        }
    )
    spec = json.loads(result.files["agents/a99/agent.json"])
    assert spec["execution_authority"] == "none"
    assert spec["advisory_only"] is True
    assert spec["human_approval"] == "required_for_execution"
    assert spec["delegation_rules"]["allow_delegation"] is False
    # A generated agent must never grant itself execution authority.
    materialize(result, str(tmp_path / "agent"))


def test_agent_id_and_spec_validation():
    with pytest.raises(ScaffoldError):
        generate_agent({"agent_id": "BAD ID!", "name": "x", "role": "y", "capabilities": ["z"]})
    with pytest.raises(ScaffoldError):
        validate_spec({}, {"name": {"type": "str", "required": True}})
    with pytest.raises(ScaffoldError):
        validate_spec({"name": 3}, {"name": {"type": "str", "required": True}})


def test_skill_generation(tmp_path):
    result = generate_skill(
        {"skill_id": "research.internet", "name": "Internet research", "description": "Fetch pages"}
    )
    spec = json.loads(result.files["skills/research.internet/skill.json"])
    assert spec["authority"] == "advisory_only"
    assert spec["required_tools"] == []
    materialize(result, str(tmp_path / "skill"))


def test_knowledge_geospatial_and_gods_eye_factories(tmp_path):
    rag = generate_knowledge_app({"app_name": "Docs QA"})
    assert "docs-qa/access_control.py" in rag.files

    geo = generate_geospatial_app({"app_name": "Map Service"})
    assert "map-service/spatial_schema.sql" in geo.files
    assert "map-service/crs.py" in geo.files
    assert "map-service/api.py" not in geo.files
    assert "map-service/map.html" not in geo.files
    assert any("proximity search and map rendering are not implemented" in warning for warning in geo.warnings)

    eye = generate_gods_eye_adapter({"app_name": "Situational"})
    adapter = json.loads(eye.files["situational/adapter.json"])
    assert adapter["mode"] == "read_only"
    assert adapter["fail_closed"] is True
    materialize(rag, str(tmp_path / "rag"))
    materialize(geo, str(tmp_path / "geo"))
    materialize(eye, str(tmp_path / "eye"))


def test_infrastructure_and_verification_factories():
    infra = generate_infrastructure({"service_name": "core", "port": 8443})
    assert "core/docker-compose.yml" in infra.files
    assert "core/rollback.md" in infra.files

    verify = generate_verification({"target_name": "orqevia"})
    assert "orqevia/tests/test_security.py" in verify.files
    assert "orqevia/tests/test_recovery.py" in verify.files


def test_materialize_refuses_overwrite_and_traversal(tmp_path):
    result = generate_project({"name": "A"})
    materialize(result, str(tmp_path / "out"))
    with pytest.raises(ScaffoldError):
        materialize(result, str(tmp_path / "out"))

    result.files["../escape.txt"] = "x"  # type: ignore[misc]
    with pytest.raises(ScaffoldError):
        materialize(result, str(tmp_path / "out2"))


def test_secret_scan_rejects_credentials():
    assert scan_secrets("aws_key = AKIAIOSFODNN7EXAMPLE") == ["aws_access_key"]
    assert scan_secrets("password = 'correct horse battery staple'") == []
    with pytest.raises(ScaffoldError):
        generate_project({"name": "Leak", "description": "api_key = 'AKIAIOSFODNN7EXAMPLE'"})


def test_repair_plan_is_read_only(tmp_path):
    (tmp_path / "src.py").write_text("x = 1\n")
    plan = plan_repair(str(tmp_path))
    assert "src.py" in plan
    assert (tmp_path / "src.py").read_text() == "x = 1\n"
    with pytest.raises(ScaffoldError):
        plan_repair(str(tmp_path / "missing"))


def test_fingerprint_is_deterministic():
    a = generate_project({"name": "A"})
    b = generate_project({"name": "A"})
    assert a.fingerprint() == b.fingerprint()


def test_engine_facade_and_version():
    engine = ScaffoldingEngine()
    assert engine.name == "orqevia.scaffolding"
    assert engine.version == SCAFFOLD_VERSION
    result = engine.project({"name": "Via Facade"})
    assert result.template_version == SCAFFOLD_VERSION


def test_generated_at_is_per_instance():
    from dataclasses import MISSING
    from datetime import datetime

    field_info = ScaffoldResult.__dataclass_fields__["generated_at"]
    # Regression: the timestamp must be produced per instance by a
    # default_factory, not frozen once at class-definition time (which shared
    # a single import-time timestamp across every generated artifact).
    assert field_info.default_factory is not MISSING
    assert field_info.default is MISSING

    first = ScaffoldResult(kind="probe", artifact_id="a", files={})
    second = ScaffoldResult(kind="probe", artifact_id="b", files={})
    datetime.fromisoformat(first.generated_at)
    datetime.fromisoformat(second.generated_at)


def test_generated_project_self_test_imports_handler():
    result = generate_project({"name": "Self Test"})
    test_module = result.files["tests/test_app.py"]
    assert "from backend.app import PORT, Handler" in test_module
    assert "HTTPConnection" in test_module
    assert 'connection.request("GET", "/health")' in test_module
    assert "response.status == 404" in test_module


def test_scaffolded_acceptance_application_end_to_end(tmp_path):
    project = generate_project({"name": "Acceptance App", "port": 8099})
    agent = generate_agent(
        {
            "agent_id": "acceptance-reviewer",
            "name": "Acceptance Reviewer",
            "role": "review",
            "capabilities": ["review"],
            "tools": ["editor"],
        }
    )
    skill = generate_skill(
        {"skill_id": "review.acceptance", "name": "Acceptance review", "description": "Review candidate artifacts"}
    )

    project_dir = tmp_path / "project"
    agent_dir = tmp_path / "agent"
    skill_dir = tmp_path / "skill"
    materialize(project, str(project_dir))
    materialize(agent, str(agent_dir))
    materialize(skill, str(skill_dir))

    # The scaffolded applications' own test suites must pass.
    for label, cwd in (("project", project_dir), ("agent", agent_dir), ("skill", skill_dir)):
        run = subprocess.run(
            [sys.executable, "-m", "pytest", "-q"],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert run.returncode == 0, f"{label} generated tests failed:\n{run.stdout}\n{run.stderr}"

    # Fail-closed safety properties hold across generated artifacts.
    agent_spec = json.loads((agent_dir / "agents" / "acceptance-reviewer" / "agent.json").read_text(encoding="utf-8"))
    assert agent_spec["execution_authority"] == "none"
    assert agent_spec["advisory_only"] is True
    assert agent_spec["human_approval"] == "required_for_execution"
    assert agent_spec["tools"] == ["editor"]
    assert agent_spec["permissions"] == []

    skill_spec = json.loads((skill_dir / "skills" / "review.acceptance" / "skill.json").read_text(encoding="utf-8"))
    assert skill_spec["authority"] == "advisory_only"
    assert skill_spec["required_tools"] == []

    # No generated file may embed credential-like content.
    for result in (project, agent, skill):
        for name, content in result.files.items():
            assert scan_secrets(content) == [], f"secret-like content in {name}"



@pytest.mark.parametrize("port", [True, False, 0, -1, 65536, "8080"])
def test_project_and_infrastructure_reject_invalid_ports(port):
    with pytest.raises(ScaffoldError):
        generate_project({"name": "Demo", "port": port})
    with pytest.raises(ScaffoldError):
        generate_infrastructure({"service_name": "demo", "port": port})


def test_project_encodes_markup_as_text():
    result = generate_project({"name": "A <tag> & B", "description": "Text <em> example"})
    html = result.files["frontend/index.html"]
    assert "<title>A &lt;tag&gt; &amp; B</title>" in html
    assert "<h1>A &lt;tag&gt; &amp; B</h1>" in html
    assert "<p>Text &lt;em&gt; example</p>" in html
    assert json.loads(result.files["config/app.json"])["name"] == "A <tag> & B"


def test_scaffold_spec_rejects_unknown_fields():
    with pytest.raises(ScaffoldError, match="unknown specification field"):
        generate_project({"name": "Demo", "unexpected": "value"})
    with pytest.raises(ScaffoldError, match="unknown specification field"):
        generate_verification({"target_name": "Demo", "extra": True})


@pytest.mark.parametrize("bad_path", ["../escape", "/absolute", "a/../../escape", "a\\b", "C:bad", "NUL.txt", "a/./b", "a//b", "trailing."])
def test_atomic_publish_rejects_unsafe_path_without_partial_output(tmp_path, bad_path):
    target = tmp_path / "new"
    result = ScaffoldResult(kind="probe", artifact_id="probe", files={"first.txt": "ok", bad_path: "bad"})
    with pytest.raises(ScaffoldError):
        materialize(result, str(target))
    assert not target.exists()
    assert not list(tmp_path.glob(".orqevia-stage-*"))


@pytest.mark.parametrize("files", [{"a": "x", "A": "y"}, {"a": "x", "a/b": "y"}])
def test_atomic_publish_rejects_collisions(tmp_path, files):
    result = ScaffoldResult(kind="probe", artifact_id="probe", files=files)
    with pytest.raises(ScaffoldError):
        materialize(result, str(tmp_path / "new"))
    assert not (tmp_path / "new").exists()


def test_atomic_publish_cleans_staging_after_write_failure(tmp_path):
    result = ScaffoldResult(kind="probe", artifact_id="probe", files={"first": "ok", "invalid": "\ud800"})
    target = tmp_path / "new"
    with pytest.raises(UnicodeEncodeError):
        materialize(result, str(target))
    assert not target.exists()
    assert not list(tmp_path.glob(".orqevia-stage-*"))


def test_atomic_publish_preserves_destination_created_during_staging(tmp_path, monkeypatch):
    import app.scaffolding as scaffolding

    publish = scaffolding._publish_new_directory
    target = tmp_path / "new"
    def competing_publish(stage, destination):
        destination.mkdir()
        publish(stage, destination)
    monkeypatch.setattr(scaffolding, "_publish_new_directory", competing_publish)
    with pytest.raises(ScaffoldError):
        materialize(generate_project({"name": "Race"}), str(target))
    assert target.is_dir()
    assert list(target.iterdir()) == []
    assert not list(tmp_path.glob(".orqevia-stage-*"))


def test_atomic_publish_refuses_overwrite_even_if_requested(tmp_path):
    target = tmp_path / "new"
    target.mkdir()
    existing = target / "existing"
    existing.write_text("preserve", encoding="utf-8")
    with pytest.raises(ScaffoldError):
        materialize(generate_project({"name": "Race"}), str(target), overwrite=True)
    assert existing.read_text(encoding="utf-8") == "preserve"
    assert list(target.iterdir()) == [existing]


def test_verification_placeholders_cannot_report_success():
    result = generate_verification({"target_name": "candidate"})
    suites = [content for name, content in result.files.items() if name.endswith(".py")]
    assert len(suites) == 7
    assert all("pytest.fail('UNQUALIFIED:" in content for content in suites)



@pytest.mark.skipif(
    os.environ.get("ORQEVIA_SCAFFOLD_CONTAINER_TEST") != "1",
    reason="Explicit disposable-container qualification only",
)
def test_generated_candidate_in_disposable_container(tmp_path):
    """Qualify a synthetic candidate without production data or authority."""
    candidate = tmp_path / "candidate"
    # Exercise the same construction adapter used by the owner workspace,
    # without starting an owner service or granting execution authority.
    from app.workspace_capabilities import scaffold

    response = scaffold({"kind": "project", "name": "独立 Qualification",
                         "description": "Isolated workspace construction fixture"})
    assert response["execution_performed"] is False
    assert response["kind"] == "project"
    result = ScaffoldResult(kind=response["kind"], artifact_id=response["artifact_id"],
                            files=response["files"], warnings=tuple(response["warnings"]))
    assert result.fingerprint() == response["fingerprint"]
    written = materialize(result, str(candidate))
    assert len(written) == len(response["files"])
    # Verify the delivered UTF-8 bytes, not merely the in-memory response.
    for path in written:
        relative = path.relative_to(candidate).as_posix()
        assert path.read_bytes() == response["files"][relative].encode("utf-8")
    # The synthetic artifact root is initially private (mkdtemp).
    candidate.chmod(0o755)
    image = subprocess.run(
        ["docker", "image", "inspect", "--format", "{{.Id}}", "python:3.12-slim"],
        check=True, capture_output=True, text=True, timeout=15,
    ).stdout.strip()
    assert image.startswith("sha256:") and len(image) == 71
    print("Scaffold qualification image:", image)
    verifier = """
import json
import os
import runpy
import sqlite3
import sys
from pathlib import Path
from http.client import HTTPConnection
from http.server import HTTPServer
from threading import Thread

root = Path('/candidate')
assert os.getuid() == 65534
assert not any(line.split()[1] == '00000000'
               for line in Path('/proc/net/route').read_text().splitlines()[1:])
try:
    (root / 'unexpected-write').write_text('denied')
except OSError:
    pass
else:
    raise AssertionError('candidate mount is writable')
assert not Path('/var/run/docker.sock').exists()
sys.path.insert(0, str(root))
from backend.app import Handler, PORT
assert PORT == 8000
server = HTTPServer(('127.0.0.1', 0), Handler)
worker = Thread(target=server.serve_forever, daemon=True)
worker.start()
connection = HTTPConnection('127.0.0.1', server.server_port, timeout=3)
try:
    connection.request('GET', '/health')
    response = connection.getresponse()
    assert response.status == 200
    assert json.loads(response.read()) == {'status': 'ok'}
    connection.request('GET', '/not-found')
    response = connection.getresponse()
    assert response.status == 404
    response.read()
finally:
    connection.close()
    server.shutdown()
    server.server_close()
    worker.join(timeout=3)
    assert not worker.is_alive()
with sqlite3.connect(':memory:') as db:
    db.executescript((root / 'backend/db/migrations/0001_init.sql').read_text())
    db.execute("INSERT INTO item VALUES ('fixture', '2026-01-01')")
    assert db.execute('SELECT id FROM item').fetchone() == ('fixture',)
assert json.loads((root / 'config/app.json').read_text())['name'] == '独立 Qualification'
assert '独立 Qualification' in (root / 'frontend/index.html').read_text()
runpy.run_path(str(root / 'tests/test_app.py'))['test_health_endpoint_contract']()
print('PASS: HTTP, SQLite, Unicode, generated test, read-only mount, UID and IPv4 route')
"""
    name = "orqevia-scaffold-test-" + uuid.uuid4().hex
    args = [
        "docker", "run", "--rm", "--name", name, "--pull=never",
        "--network=none", "--read-only", "--user=65534:65534",
        "--cap-drop=ALL", "--security-opt=no-new-privileges",
        "--memory=128m", "--cpus=1", "--pids-limit=32",
        "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=16m",
        "--mount", f"type=bind,source={candidate},target=/candidate,readonly",
        image, "python", "-I", "-B", "-c", verifier,
    ]
    try:
        run = subprocess.run(args, capture_output=True, text=True, timeout=45)
        assert run.returncode == 0, run.stdout + "\n" + run.stderr
        print(run.stdout)
    finally:
        subprocess.run(
            ["docker", "rm", "-f", name],
            capture_output=True, text=True, timeout=15, check=False,
        )


def _inventory_spec():
    return {
        "version": 1, "template": "inventory", "title": "Inventory 库存",
        "record": "Item", "fields": [
            {"id": "name", "type": "text", "label": "Item name"},
            {"id": "quantity", "type": "integer", "label": "Quantity"},
            {"id": "minimum", "type": "integer", "label": "Low-stock threshold"},
        ],
    }


def test_inventory_compiler_accepts_only_fixed_declarative_contract():
    from app.scaffolding import generate_inventory_project

    spec = _inventory_spec()
    candidate = generate_inventory_project(spec)
    assert candidate.kind == "inventory_project"
    assert set(candidate.files) == {"inventory.py", "config/app.json", "README.md"}
    assert json.loads(candidate.files["config/app.json"]) == spec
    assert candidate.fingerprint() == generate_inventory_project(spec).fingerprint()
    assert ScaffoldingEngine().inventory_project(spec).fingerprint() == candidate.fingerprint()
    for invalid in (
        {**spec, "version": True}, {**spec, "template": "tasks"},
        {**spec, "records": []}, {**spec, "title": "\ud800"},
        {**spec, "fields": [{"id": "command", "type": "text", "label": "Command"}]},
    ):
        with pytest.raises(ScaffoldError):
            generate_inventory_project(invalid)


def test_generated_inventory_runs_across_processes_and_preserves_portable_records(tmp_path):
    from app.scaffolding import generate_inventory_project

    spec = _inventory_spec()
    candidate = tmp_path / "candidate"
    materialize(generate_inventory_project(spec), str(candidate))
    source_hashes = {
        file.relative_to(candidate): hashlib.sha256(file.read_bytes()).hexdigest()
        for file in candidate.rglob("*")
        if file.is_file()
    }
    data = tmp_path / "inventory.json"

    def invoke(*args, ok=True, message=None):
        run = subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(candidate / "inventory.py"),
             "--data", str(data), *args],
            cwd=tmp_path, capture_output=True, text=True, encoding="utf-8", timeout=10,
        )
        assert run.returncode == (0 if ok else 2), run.stderr
        if not ok:
            assert not run.stdout
        if message is not None:
            assert message in run.stderr
            assert str(data) not in run.stderr
        return json.loads(run.stdout) if ok else None

    assert invoke("list") == []
    assert not data.exists()
    first = invoke("add", "Widget 库存", "4", "5")
    second = invoke("add", "Spare", "9", "2")
    assert first["id"] != second["id"]
    assert invoke("metrics") == {"items": 2, "units_on_hand": 13, "low_stock": 1}
    original = data.read_bytes()
    invoke("add", "Invalid", "-1", "0", ok=False, message="whole numbers")
    invoke("add", " ", "1", "0", ok=False, message="nonempty item name")
    invoke("update", "missing", "Invalid", "1", "1", ok=False, message="Run list")
    assert not data.with_name(data.name + ".lock").exists()
    invoke("remove", first["id"], ok=False)
    assert data.read_bytes() == original
    invoke("update", first["id"], "Widget 库存", "12", "5")
    assert invoke("metrics") == {"items": 2, "units_on_hand": 21, "low_stock": 0}
    exported = invoke("export")
    assert exported == json.loads(data.read_text(encoding="utf-8"))
    assert exported["schema"] == "orqevia.application.v1"
    assert exported["spec"] == spec
    assert exported["records"][0]["quantity"] == 12
    lock = data.with_name(data.name + ".lock")
    lock.touch()
    original = data.read_bytes()
    invoke("add", "Contending writer", "1", "1", ok=False, message="writer lock exists")
    assert lock.exists() and data.read_bytes() == original
    lock.unlink()
    invoke("remove", second["id"], "--confirm")
    assert invoke("list") == [exported["records"][0]]
    snapshot = data.read_bytes()
    malformed = {**exported, "records": [dict(first, quantity=True)]}
    data.write_text(json.dumps(malformed), encoding="utf-8")
    original = data.read_bytes()
    invoke("add", "Refuse corrupt state", "1", "1", ok=False, message="data is invalid or incompatible")
    assert data.read_bytes() == original
    assert not lock.exists()

    # Ambiguous portable JSON must not be silently reinterpreted and overwritten.
    wrong_spec = {**exported, "spec": {**spec, "version": True}}
    wrong_number = {**exported, "spec": {**spec, "version": 1.0}}
    duplicate_record = json.dumps(exported).replace('"quantity": 12', '"quantity": 0, "quantity": 12', 1)
    duplicate_schema = json.dumps(exported).replace('"schema":', '"schema": "wrong", "schema":', 1)
    nonfinite_record = json.dumps(exported).replace('"quantity": 12', '"quantity": NaN', 1)
    for invalid in (json.dumps(wrong_spec), json.dumps(wrong_number),
                    duplicate_record, duplicate_schema, nonfinite_record):
        data.write_text(invalid, encoding="utf-8")
        original = data.read_bytes()
        invoke("list", ok=False)
        invoke("export", ok=False)
        invoke("add", "Do not rewrite ambiguous state", "1", "1", ok=False)
        assert data.read_bytes() == original
        assert not lock.exists()

    # Operator-controlled recovery from an exact known-good synthetic snapshot.
    data.write_bytes(snapshot)
    expected = {"items": 1, "units_on_hand": 12, "low_stock": 0}
    assert invoke("metrics") == expected
    assert data.read_bytes() == snapshot

    # Relocate the same generated source and recovered records without ORQEVIA.
    original_candidate, original_data = candidate, data
    candidate = tmp_path / "relocated" / "candidate"
    shutil.copytree(original_candidate, candidate)
    data = candidate.parent / "restored.json"
    data.write_bytes(snapshot)
    assert invoke("metrics") == expected
    assert invoke("list") == [exported["records"][0]]
    assert invoke("export") == json.loads(snapshot)
    assert data.read_bytes() == original_data.read_bytes() == snapshot
    for root in (original_candidate, candidate):
        assert {
            file.relative_to(root): hashlib.sha256(file.read_bytes()).hexdigest()
            for file in root.rglob("*")
            if file.is_file()
        } == source_hashes


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="FIFO is POSIX-specific")
def test_inventory_rejects_fifo_without_blocking_or_replacing_it(tmp_path):
    import stat
    from app.scaffolding import generate_inventory_project

    candidate = tmp_path / "candidate"
    materialize(generate_inventory_project(_inventory_spec()), str(candidate))
    data = tmp_path / "inventory.json"
    os.mkfifo(data)
    for args in (("list",), ("export",), ("add", "Item", "1", "0")):
        run = subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(candidate / "inventory.py"),
             "--data", str(data), *args],
            cwd=tmp_path, capture_output=True, text=True, timeout=5,
        )
        assert run.returncode == 2, run.stderr
        assert stat.S_ISFIFO(data.stat().st_mode)
        assert not data.with_name(data.name + ".lock").exists()
    # Recover with a regular file in the same operator-owned directory.
    data.unlink()
    run = subprocess.run(
        [sys.executable, "-I", "-S", "-B", str(candidate / "inventory.py"),
         "--data", str(data), "add", "Item", "1", "0"],
        cwd=tmp_path, capture_output=True, text=True, timeout=5,
    )
    assert run.returncode == 0, run.stderr
    assert json.loads(run.stdout)["quantity"] == 1


@pytest.mark.skipif(
    os.environ.get("ORQEVIA_SCAFFOLD_CONTAINER_TEST") != "1",
    reason="Explicit disposable-container qualification only",
)
def test_functional_inventory_in_disposable_container(tmp_path):
    """Run the exact generated application with synthetic data and no network."""
    candidate = tmp_path / "inventory-candidate"
    materialize(ScaffoldingEngine().inventory_project(_inventory_spec()), str(candidate))
    candidate.chmod(0o755)
    image = subprocess.run(
        ["docker", "image", "inspect", "--format", "{{.Id}}", "python:3.12-slim"],
        check=True, capture_output=True, text=True, timeout=15,
    ).stdout.strip()
    assert image.startswith("sha256:") and len(image) == 71
    verifier = """
import json
import os
from pathlib import Path
import subprocess
import sys

root = Path('/candidate')
assert os.getuid() == 65534
assert not Path('/var/run/docker.sock').exists()
assert not any(line.split()[1] == '00000000'
               for line in Path('/proc/net/route').read_text().splitlines()[1:])
try:
    (root / 'unexpected-write').write_text('denied')
except OSError:
    pass
else:
    raise AssertionError('candidate mount writable')
data = Path('/tmp/inventory.json')
def run(*args, ok=True):
    result = subprocess.run(
        [sys.executable, '-I', '-B', str(root / 'inventory.py'),
         '--data', str(data), *args],
        capture_output=True, text=True, timeout=5, cwd='/tmp',
    )
    assert result.returncode == (0 if ok else 2), result.stderr
    return json.loads(result.stdout) if ok else None
assert run('list') == []
item = run('add', 'Synthetic part', '4', '5')
assert run('metrics') == {'items': 1, 'units_on_hand': 4, 'low_stock': 1}
before = data.read_bytes()
run('add', 'Invalid', '-1', '0', ok=False)
assert data.read_bytes() == before
run('update', item['id'], 'Synthetic part', '12', '5')
assert run('metrics') == {'items': 1, 'units_on_hand': 12, 'low_stock': 0}
export = run('export')
assert export == json.loads(data.read_text())
assert export['schema'] == 'orqevia.application.v1'
assert export['spec'] == json.loads((root / 'config/app.json').read_text())
run('remove', item['id'], '--confirm')
assert run('list') == []
print('PASS: offline inventory CRUD, metrics, persistence, invalid-input rejection, portable export, read-only source and non-root execution')
"""
    name = "orqevia-inventory-test-" + uuid.uuid4().hex
    args = [
        "docker", "run", "--rm", "--name", name, "--pull=never",
        "--network=none", "--read-only", "--user=65534:65534",
        "--cap-drop=ALL", "--security-opt=no-new-privileges",
        "--memory=128m", "--cpus=1", "--pids-limit=32",
        "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=16m,mode=1777",
        "--mount", f"type=bind,source={candidate},target=/candidate,readonly",
        image, "python", "-I", "-B", "-c", verifier,
    ]
    try:
        run = subprocess.run(args, capture_output=True, text=True, timeout=60)
        assert run.returncode == 0, run.stdout + "\n" + run.stderr
        print(run.stdout)
        print("Inventory qualification image:", image)
    finally:
        subprocess.run(
            ["docker", "rm", "-f", name],
            capture_output=True, text=True, timeout=15, check=False,
        )


def test_project_and_agent_fingerprints_are_independent_of_generation_time(monkeypatch):
    import app.scaffolding as scaffolding

    agent_spec = {"agent_id": "a99", "name": "Builder", "role": "implementation",
                  "capabilities": ["implement"]}
    factories = [(generate_project, {"name": "Demo"}), (generate_agent, agent_spec)]
    for factory, spec in factories:
        monkeypatch.setattr(scaffolding, "_utcnow_iso", lambda: "2026-01-01T00:00:00+00:00")
        first = factory(spec)
        monkeypatch.setattr(scaffolding, "_utcnow_iso", lambda: "2026-01-02T00:00:00+00:00")
        second = factory(spec)
        assert first.files == second.files
        assert first.fingerprint() == second.fingerprint()
        assert "generated_at" in json.loads(first.to_json())


def test_generated_healthcheck_works_without_curl(tmp_path):
    import runpy
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from threading import Thread

    shell = shutil.which("sh")
    if shell is None:
        pytest.skip("POSIX shell unavailable")
    server = HTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    root = tmp_path / "health-project"
    worker = None
    try:
        result = generate_project({"name": "Health", "port": server.server_port})
        materialize(result, str(root))
        server.RequestHandlerClass = runpy.run_path(str(root / "backend/app.py"))["Handler"]
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        worker.start()
        script = root / "deploy/healthcheck.sh"
        assert "curl" not in script.read_text()
        env = {**os.environ, "PATH": str(tmp_path)}
        # Only the running Python interpreter is exposed to the generated script.
        try:
            (tmp_path / "python").symlink_to(sys.executable)
        except (OSError, NotImplementedError):
            pytest.skip("Interpreter symlink unavailable")
        assert subprocess.run([shell, str(script)], env=env, timeout=10).returncode == 0
    finally:
        if worker is not None:
            server.shutdown()
            worker.join(timeout=3)
        server.server_close()
    assert subprocess.run([shell, str(script)], env=env, timeout=10).returncode != 0
