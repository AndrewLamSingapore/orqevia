import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts import qualify_neuralese_real_model as n


class NeuraleseQualificationTests(unittest.TestCase):
    def test_balanced_reproducible_fixtures(self):
        rows=list(n.fixtures(42,16))
        self.assertEqual(rows,list(n.fixtures(42,16)))
        self.assertNotEqual(rows,list(n.fixtures(43,16)))
        self.assertEqual(sum(r[3] for r in rows),8)
        self.assertEqual(len({r[2] for r in rows}),16)
        for prefix,wrong,question,label in rows:
            self.assertNotEqual(prefix,wrong)
            self.assertNotIn(prefix,question)
            self.assertIn(("red","blue")[label],prefix)

    def test_invalid_inputs(self):
        for seed,count in ((-1,8),(True,8),(0,7),(0,65),(0,9),(0,True)):
            with self.assertRaises(ValueError):
                list(n.fixtures(seed,count))

    def test_offline_gate_precedes_loading(self):
        with patch.dict(os.environ,{"ORQEVIA_NEURALESE_ISOLATED":"0"}):
            with self.assertRaises(PermissionError):
                n.run("/nonexistent","bad",0,8)

    def test_snapshot_manifest_changes(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for name in n.FILES:
                (root/name).write_text(name)
            first=n.digest_snapshot(root)
            (root/"model.safetensors").write_text("changed")
            self.assertNotEqual(first,n.digest_snapshot(root))
            (root/"unexpected.py").write_text("")
            with self.assertRaises(ValueError):
                n.digest_snapshot(root)
