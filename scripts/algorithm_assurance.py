"""Offline OAAF seed registry structural validator; no certification authority."""

import argparse
import json
import re
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / "governance" / "algorithm-assurance" / "registry.json"
OWNER = "AndrewLamSingapore/"
REPOSITORIES = frozenset(
    OWNER + name
    for name in (
        "orqevia",
        "velyqua",
        "the-portal",
        "living-worlds",
        "sky-tablet",
        "authority-engine",
        "maxwell-operations-toolkit",
        "velyqua-website",
        "lam-flask-portfolio",
        "AndrewLamSingapore",
    )
)
MAX_BYTES = 1_000_000


def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def fail_constant(value):
    raise ValueError("non-finite JSON constant")


def load_registry(path):
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("registry exceeds size limit")
    return json.loads(raw, object_pairs_hook=unique_pairs, parse_constant=fail_constant)


def exact(obj, keys):
    if not isinstance(obj, dict) or set(obj) != set(keys):
        raise ValueError("invalid object fields")


def matches(value, pattern):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def valid_path(value):
    if not matches(value, r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*"):
        return False
    return all(part not in (".", "..") for part in value.split("/")) and not PurePosixPath(value).is_absolute()


def assess(registry):
    exact(registry, ("schema_version", "observed_date", "scope", "control_plane", "retired_systems", "repositories"))
    if type(registry["schema_version"]) is not int or registry["schema_version"] != 1:
        raise ValueError("unsupported schema")
    from datetime import date

    if not matches(registry["observed_date"], r"\d{4}-\d{2}-\d{2}"):
        raise ValueError("invalid observation date")
    date.fromisoformat(registry["observed_date"])
    if (
        registry["scope"] != "partial_seed"
        or registry["control_plane"] != OWNER + "orqevia"
        or registry["retired_systems"] != ["JARVIS PRIME"]
    ):
        raise ValueError("invalid v1 scope or authority")
    rows = registry["repositories"]
    if not isinstance(rows, list) or len(rows) != len(REPOSITORIES):
        raise ValueError("expected ten active repositories")
    repos, ids = set(), set()
    for row in rows:
        exact(row, ("repository", "observed_commit", "inventory_complete", "algorithms"))
        name = row["repository"]
        if not isinstance(name, str) or name not in REPOSITORIES or name in repos:
            raise ValueError("unknown or duplicate repository")
        repos.add(name)
        if not matches(row["observed_commit"], r"[0-9a-f]{40}") or row["inventory_complete"] is not False:
            raise ValueError("invalid source revision or premature inventory claim")
        entries = row["algorithms"]
        if not isinstance(entries, list) or not 1 <= len(entries) <= 1000:
            raise ValueError("invalid algorithm collection")
        paths = set()
        for entry in entries:
            exact(entry, ("id", "path", "priority", "maturity", "qualification"))
            identity = entry["id"]
            if not matches(identity, r"[A-Z][A-Z0-9-]{2,63}") or identity in ids:
                raise ValueError("invalid or duplicate algorithm identifier")
            ids.add(identity)
            path = entry["path"]
            if not valid_path(path) or path in paths:
                raise ValueError("invalid or duplicate source path")
            paths.add(path)
            if entry["priority"] not in ("P0", "P1", "P2"):
                raise ValueError("invalid priority")
            if entry["maturity"] != "A0" or entry["qualification"] != "unverified":
                raise ValueError("v1 cannot attest qualification")
    return {
        "registry_valid": True,
        "repositories": len(repos),
        "registered_components": len(ids),
        "inventory_complete": False,
        "production_authorized": False,
        "qualification": "BLOCKED",
        "reason": "partial seed; no independent evidence verifier",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=DEFAULT)
    parser.add_argument(
        "--require-qualified",
        action="store_true",
        help="fail closed until an independent qualification verifier exists",
    )
    args = parser.parse_args()
    try:
        result = assess(load_registry(args.registry))
    except (OSError, ValueError, TypeError, RecursionError) as exc:
        parser.exit(2, f"Invalid assurance registry: {exc}\n")
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 1 if args.require_qualified else 0


if __name__ == "__main__":
    raise SystemExit(main())
