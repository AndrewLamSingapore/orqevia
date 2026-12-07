"""Package a reviewed canonical source snapshot without importing owner runtime code."""

import argparse
import ast
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

REVISION = "99868d6718ba6ba0f97f24c42e20c400bf7818c6"
SOURCES = {
    "app/scaffolding.py": "37d444093af85ab273d141145c625e04d0c784d4",
    "config/agent_registry.json": "9d7fe156343de6738153f903bd099b3a459714df",
    "app/fabric_registry.py": "f26ee121378191b87e412ee54a9f904fe6d7a797",
    "app/academy.py": "7f48a514526a9fb3c1c8f87c6b58eddf6f730628",
    "app/governed_knowledge.py": "7d04abc1f8d4c835922145420d20202fae34cea2",
    "app/orqevia/ui.py": "25ecb8048574f30a9f7fecde17dec23915f56bd4",
}


def read_source(checkout, name):
    raw = subprocess.check_output(
        ["git", "-C", str(checkout), "show", f"{REVISION}:{name}"], timeout=15
    )
    blob = hashlib.sha1(
        b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw, usedforsecurity=False
    ).hexdigest()
    if blob != SOURCES[name]:
        raise ValueError(f"Canonical blob mismatch: {name}")
    return raw


def assignment(source, name):
    for statement in ast.parse(source).body:
        if isinstance(statement, ast.Assign):
            targets = statement.targets
        elif isinstance(statement, ast.AnnAssign):
            targets = [statement.target]
        else:
            continue
        if any(isinstance(target, ast.Name) and target.id == name for target in targets):
            return statement.value
    raise ValueError(f"Canonical assignment missing: {name}")


def catalog(source):
    agents = json.loads(source["config/agent_registry.json"])["agents"]
    ids = {agent["agent_id"] for agent in agents}
    responsibilities = [item["id"] for agent in agents for item in agent["responsibilities"]]
    entries = assignment(source["app/fabric_registry.py"], "_FABRICS")
    rooms = assignment(source["app/academy.py"], "TEN_ROOMS")
    if not isinstance(entries, ast.List) or not isinstance(rooms, ast.Tuple):
        raise ValueError("Unexpected canonical catalog shape")
    fabric_ids = [
        ast.literal_eval(item.args[0])
        for item in entries.elts
        if isinstance(item, ast.Call) and isinstance(item.func, ast.Name) and item.func.id == "_f"
    ]
    if (
        len(agents) != len(ids)
        or len(responsibilities) != len(set(responsibilities))
        or len(fabric_ids) != len(entries.elts)
        or len(fabric_ids) != len(set(fabric_ids))
    ):
        raise ValueError("Ambiguous canonical source catalog")
    return {
        "schema": "orqevia.studio.source-catalog.v1",
        "source_revision": REVISION,
        "source_blobs": SOURCES,
        "agent_identities": len(ids),
        "owned_responsibilities": len(responsibilities),
        "fabric_contracts": len(fabric_ids),
        "academy_rooms": len(rooms.elts),
        "library_source_present": bool(source["app/governed_knowledge.py"]),
        "gods_eye_source_present": bool(source["app/orqevia/ui.py"]),
        "classification": "SOURCE_INVENTORY_ONLY",
        "live_service_status": "UNVERIFIED",
        "execution_authority": False,
    }


def write_file(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(data)
    try:
        temporary.chmod(0o644)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def package(checkout):
    source = {name: read_source(checkout, name) for name in SOURCES}
    report = catalog(source)
    compile(source["app/scaffolding.py"], "scaffolding.py", "exec")
    target = Path(__file__).resolve().parent / "workspace"
    write_file(target / "_canonical_scaffolding.py", source["app/scaffolding.py"])
    write_file(
        target / "_canonical_source_catalog.json",
        (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("utf-8"),
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("canonical_checkout", type=Path)
    args = parser.parse_args()
    print(json.dumps(package(args.canonical_checkout), indent=2))
