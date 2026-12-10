import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import algorithm_semantic_graph as graph


class SemanticTests(unittest.TestCase):
    def test_python_structure(self):
        data = graph.parse("a.py", "import math\nclass A:\n def f(self,x):\n  return math.sqrt(x)\n")
        self.assertEqual(data["symbols"][0]["name"], "A.f")
        self.assertIn("sqrt", [r["target"] for r in data["references"]])
        self.assertEqual(data["references"][0]["kind"], "import_specifier")

    def test_typescript_structure(self):
        data = graph.parse(
            "a.ts", "import { f } from './f'; class A { run(x:number) { return f(x); } } const g = (x:number) => x+1;"
        )
        self.assertEqual(data["status"], "typescript_ast")
        self.assertEqual([s["name"] for s in data["symbols"]], ["A.run", "g"])
        self.assertIn("f", [r["target"] for r in data["references"]])

    def test_identity_is_revision_bound(self):
        self.assertNotEqual(graph.identity("repo", "rev1", "a.py"), graph.identity("repo", "rev2", "a.py"))
        self.assertEqual(graph.identity("a", "b"), graph.identity("a", "b"))


if __name__ == "__main__":
    unittest.main()
