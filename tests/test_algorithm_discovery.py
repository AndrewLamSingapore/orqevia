import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import algorithm_discovery as discovery


class DiscoveryTests(unittest.TestCase):
    def test_complete_tree_inventory(self):
        index = discovery.validate()
        self.assertEqual(len(index["repositories"]), 10)
        self.assertFalse(index["symbol_discovery_complete"])
        self.assertGreater(index["totals"]["candidate_code"], 0)

    def test_python_nested_functions(self):
        mode, symbols = discovery.symbols("example.py", "class C:\n def f(self):\n  async def g(): pass\n")
        self.assertEqual(mode, "python_ast")
        self.assertEqual([s["name"] for s in symbols], ["C.f", "C.f.g"])

    def test_lexical_is_not_ast(self):
        mode, symbols = discovery.symbols("a.ts", "export const f = (x) => x;\nfunction g() {}")
        self.assertEqual(mode, "lexical_heuristic")
        self.assertEqual([s["name"] for s in symbols], ["f", "g"])

    def test_unsupported_is_explicit(self):
        self.assertEqual(discovery.symbols("a.ipynb", "{}"), ("manual_review", []))


if __name__ == "__main__":
    unittest.main()
