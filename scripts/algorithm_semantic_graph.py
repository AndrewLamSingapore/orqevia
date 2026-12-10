"""Build source-bound candidate passports and a syntactic reference graph, never certify."""

import argparse
import ast
import hashlib
import json
from pathlib import Path
import subprocess
from algorithm_discovery import INDEX, MAX_FILE, git, read_json, require, scan, validate

PARSER = Path(__file__).resolve().parents[1] / "tools/assurance-parser/parse.mjs"
JS_EXT = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx"}


def identity(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=True, separators=(",", ":")).encode()).hexdigest()


class PythonGraph(ast.NodeVisitor):
    def __init__(self):
        self.scope, self.symbols, self.references = [], [], []

    def visit_ClassDef(self, node):
        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    def visit_FunctionDef(self, node):
        self.scope.append(node.name)
        self.symbols.append({"name": ".".join(self.scope), "line": node.lineno, "kind": "python_ast_callable"})
        self.generic_visit(node)
        self.scope.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Lambda(self, node):
        self.scope.append(f"<lambda@{node.lineno}:{node.col_offset}>")
        self.symbols.append({"name": ".".join(self.scope), "line": node.lineno, "kind": "python_ast_callable"})
        self.generic_visit(node)
        self.scope.pop()

    def ref(self, node, kind, target):
        self.references.append({"scope": ".".join(self.scope), "line": node.lineno, "kind": kind, "target": target})

    def visit_Import(self, node):
        for entry in node.names:
            self.ref(node, "import_specifier", entry.name)

    def visit_ImportFrom(self, node):
        self.ref(node, "import_specifier", "." * node.level + (node.module or ""))

    def visit_Call(self, node):
        name = (
            node.func.id
            if isinstance(node.func, ast.Name)
            else node.func.attr
            if isinstance(node.func, ast.Attribute)
            else None
        )
        if name:
            self.ref(node, "unresolved_call_name", name)
        self.generic_visit(node)


def parse(path, source):
    if Path(path).suffix.lower() == ".py":
        visitor = PythonGraph()
        visitor.visit(ast.parse(source, filename=path))
        return {"status": "python_ast", "symbols": visitor.symbols, "references": visitor.references}
    result = subprocess.run(
        ["node", str(PARSER)],
        input=json.dumps({"path": path, "source": source}),
        text=True,
        capture_output=True,
        check=True,
        timeout=20,
    )
    return json.loads(result.stdout)


def build(index, repository, checkout):
    preliminary = scan(index, repository, checkout)
    row = next(r for r in index["repositories"] if r["repository"] == repository)
    inventory = read_json(INDEX.parent / (repository.split("/")[1] + ".json"))
    entries = {p: (sha, size, kind) for p, sha, size, _, kind in inventory["entries"]}
    nodes, edges, coverage = [], [], []
    for file in preliminary["files"]:
        path = file["path"]
        sha, size, kind = entries[path]
        file_id = identity(repository, row["commit"], path, sha)
        nodes.append({"id": file_id, "type": "file", "path": path, "source_blob": sha, "classification": kind})
        parsed = {"status": file["status"], "symbols": file["symbols"], "references": []}
        ext = Path(path).suffix.lower()
        if (
            kind in ("candidate_code", "test_code", "generated_or_vendor_code")
            and size is not None
            and size <= MAX_FILE
            and (ext == ".py" or ext in JS_EXT)
        ):
            try:
                raw = git(checkout, "cat-file", "blob", sha)
                require(len(raw) == size, "blob size mismatch")
                parsed = parse(path, raw.decode("utf-8-sig"))
            except (UnicodeError, SyntaxError, RecursionError, subprocess.SubprocessError, ValueError):
                parsed = {"status": "manual_review_parser_failure", "symbols": [], "references": []}
        coverage.append(
            {
                "path": path,
                "status": parsed["status"],
                "symbols": len(parsed["symbols"]),
                "references": len(parsed["references"]),
            }
        )
        for ordinal, symbol in enumerate(parsed["symbols"]):
            sid = identity(file_id, symbol["name"], symbol["line"], symbol["kind"], ordinal)
            nodes.append(
                {
                    "id": sid,
                    "type": "symbol_candidate",
                    "name": symbol["name"],
                    "line": symbol["line"],
                    "kind": symbol["kind"],
                    "path": path,
                    "source_blob": sha,
                    "classification": kind,
                    "maturity": "A0",
                    "qualification": "unverified",
                    "purpose": None,
                    "complexity": None,
                    "verification_evidence": [],
                    "criticality": None,
                }
            )
            edges.append({"from": file_id, "to": sid, "kind": "syntactic_contains", "status": "source_observed"})
        for ordinal, ref in enumerate(parsed["references"]):
            rid = identity(file_id, "reference", ordinal, ref["line"], ref["target"])
            nodes.append({"id": rid, "type": "reference_candidate", "path": path, **ref})
            edges.append({"from": file_id, "to": rid, "kind": "syntactic_reference", "status": "unresolved"})
    return {
        "schema_version": 1,
        "repository": repository,
        "commit": row["commit"],
        "tree": row["tree"],
        "qualification": "BLOCKED",
        "production_authorized": False,
        "dependency_resolution_complete": False,
        "algorithm_discovery_complete": False,
        "coverage": coverage,
        "nodes": nodes,
        "edges": edges,
        "limitations": [
            "Source structure is not semantic algorithm identity.",
            "Reference names are not resolved call targets or verified runtime dependencies.",
            "Manual review and independent qualification are required.",
        ],
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repository", required=True)
    ap.add_argument("--checkout", required=True, type=Path)
    args = ap.parse_args()
    try:
        graph = build(validate(), args.repository, args.checkout)
        print(json.dumps(graph, ensure_ascii=True, sort_keys=True, allow_nan=False))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        ap.exit(2, f"Semantic discovery failed: {exc}\n")


if __name__ == "__main__":
    main()
