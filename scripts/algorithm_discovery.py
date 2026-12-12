"""Offline pinned tree inventory validation and best-effort symbol discovery."""

import argparse
import ast
from collections import Counter
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
from algorithm_assurance import REPOSITORIES

ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "governance/algorithm-assurance/discovery/index.json"
KINDS = {"candidate_code", "test_code", "generated_or_vendor_code", "configuration", "other", "submodule", "symlink"}
SHA = re.compile(r"[0-9a-f]{40}")
MAX_FILE = 2_000_000


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_pairs)


def validate(index_path=INDEX):
    index = read_json(index_path)
    require(
        index["schema_version"] == 1
        and index["symbol_discovery_complete"] is False
        and index["algorithm_certification_complete"] is False,
        "invalid discovery scope",
    )
    require(index["retired_systems"] == ["JARVIS PRIME"], "retired scope")
    require(index["control_plane"] == "AndrewLamSingapore/orqevia", "wrong control plane")
    names, totals = set(), Counter()
    for row in index["repositories"]:
        name = row["repository"]
        require(name in REPOSITORIES and name not in names, "unexpected or duplicate repository")
        names.add(name)
        expected = index_path.parent / (name.split("/")[1] + ".json")
        require(
            row["inventory_path"] == "governance/algorithm-assurance/discovery/" + expected.name,
            "inventory path mismatch",
        )
        data = read_json(expected)
        require(
            data["schema_version"] == 1
            and data["repository"] == name
            and data["commit"] == row["commit"]
            and data["tree"] == row["tree"]
            and data["tree_complete"] is True,
            "inventory identity mismatch",
        )
        require(SHA.fullmatch(row["commit"]) and SHA.fullmatch(row["tree"]), "invalid revision")
        require(
            data["entry_fields"] == ["path", "object_sha", "size_bytes", "git_mode", "classification"],
            "invalid entry schema",
        )
        paths, counts = set(), Counter()
        for path, sha, size, mode, kind in data["entries"]:
            require(
                isinstance(path, str)
                and path
                and not PurePosixPath(path).is_absolute()
                and all(p not in ("", ".", "..") for p in path.split("/"))
                and path not in paths,
                "invalid or duplicate path",
            )
            require(
                SHA.fullmatch(sha) and mode in ("100644", "100755", "120000", "160000") and kind in KINDS,
                "invalid object metadata",
            )
            require((size is None and mode == "160000") or (type(size) is int and size >= 0), "invalid object size")
            paths.add(path)
            counts[kind] += 1
        require(len(paths) == row["entries"] and dict(counts) == row["counts"], "count mismatch")
        totals.update(counts)
    require(names == REPOSITORIES and dict(totals) == index["totals"], "incomplete inventory")
    return index


def git(checkout, *args):
    return subprocess.check_output(["git", "-C", str(checkout), *args], stderr=subprocess.PIPE, timeout=60)


class PythonSymbols(ast.NodeVisitor):
    def __init__(self):
        self.scope, self.symbols = [], []

    def visit_ClassDef(self, node):
        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    def visit_FunctionDef(self, node):
        self.symbols.append(
            {"name": ".".join(self.scope + [node.name]), "line": node.lineno, "kind": "python_function"}
        )
        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    visit_AsyncFunctionDef = visit_FunctionDef


PATTERNS = {
    "javascript": re.compile(
        r"\b(?:async\s+)?function\s+([\w$]+)|\b(?:const|let|var)\s+([\w$]+)\s*=\s*(?:async\s*)?(?:\([^\n]*\)|[\w$]+)\s*=>"
    ),
    "sql": re.compile(r"\bCREATE\s+(?:OR\s+REPLACE\s+)?(?:FUNCTION|PROCEDURE|TRIGGER)\s+([\w.]+)", re.I),
    "shell": re.compile(r"^\s*(?:function\s+)?([\w-]+)\s*\(\s*\)\s*\{", re.M),
}


def symbols(path, source):
    ext = Path(path).suffix.lower()
    if ext == ".py":
        visitor = PythonSymbols()
        visitor.visit(ast.parse(source, filename=path))
        return "python_ast", visitor.symbols
    family = (
        "javascript"
        if ext in (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx")
        else "sql"
        if ext == ".sql"
        else "shell"
        if ext in (".sh", ".bash", ".zsh")
        else None
    )
    if family is None:
        return "manual_review", []
    found = [
        {
            "name": next(g for g in match.groups() if g is not None),
            "line": source.count("\n", 0, match.start()) + 1,
            "kind": family + "_lexical_candidate",
        }
        for match in PATTERNS[family].finditer(source)
    ]
    return "lexical_heuristic", found


def scan(index, repository, checkout):
    rows = [r for r in index["repositories"] if r["repository"] == repository]
    require(len(rows) == 1, "repository not in discovery index")
    row = rows[0]
    tree = git(checkout, "rev-parse", row["commit"] + "^{tree}").decode().strip()
    require(tree == row["tree"], "checkout lacks pinned tree")
    inventory = read_json(INDEX.parent / (repository.split("/")[1] + ".json"))
    actual = {}
    for item in git(checkout, "ls-tree", "-r", "-z", row["commit"]).split(b"\0"):
        if not item:
            continue
        meta, path = item.split(b"\t", 1)
        mode, _, sha = meta.decode().split()
        actual[path.decode("utf-8")] = (mode, sha)
    require(len(actual) == len(inventory["entries"]), "tree entry count mismatch")
    findings = []
    for path, sha, size, mode, kind in inventory["entries"]:
        require(actual.get(path) == (mode, sha), "tree entry mismatch")
        if kind not in ("candidate_code", "test_code", "generated_or_vendor_code"):
            findings.append({"path": path, "status": "manual_review_category", "symbols": []})
            continue
        if size is None or size > MAX_FILE:
            findings.append({"path": path, "status": "manual_review_size", "symbols": []})
            continue
        try:
            raw = git(checkout, "cat-file", "blob", sha)
            require(len(raw) == size, "blob size mismatch")
            status, found = symbols(path, raw.decode("utf-8-sig"))
        except (UnicodeError, SyntaxError, RecursionError):
            status, found = "manual_review_parse", []
        findings.append({"path": path, "status": status, "symbols": found})
    return {
        "repository": repository,
        "commit": row["commit"],
        "symbol_discovery_complete": False,
        "limitation": "Python AST definitions and lexical candidates are not verified algorithms; inline logic, aliases, notebooks, SQL expressions and unsupported languages need review.",
        "files": findings,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository")
    parser.add_argument("--checkout", type=Path)
    args = parser.parse_args()
    try:
        index = validate()
        require(bool(args.repository) == bool(args.checkout), "supply repository and checkout together")
        result = (
            scan(index, args.repository, args.checkout)
            if args.repository
            else {
                "repositories": len(index["repositories"]),
                "totals": index["totals"],
                "symbol_discovery_complete": False,
            }
        )
        print(json.dumps(result, ensure_ascii=True, sort_keys=True, allow_nan=False))
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        parser.exit(2, f"Discovery failed: {exc}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
