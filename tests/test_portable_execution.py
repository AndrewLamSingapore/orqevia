import base64
import hashlib
import html
import re
import queue
import threading
from urllib.parse import urlencode
from urllib.request import build_opener, ProxyHandler, Request
from urllib.error import HTTPError
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

from app.evidence_product import validate_receipt
from scripts.build_portable_execution import FILES, ROOT, build, build_quickstart
from scripts.public_execution_lab import execute


class PortableExecutionTests(unittest.TestCase):
    def test_quickstart_bundle_launcher_and_real_loopback_objective(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = root / "quickstart.zip"
            manifest = build_quickstart(first, root / "first.pyz")
            second = root / "repeat.zip"
            build_quickstart(second, root / "second.pyz")
            self.assertEqual(first.read_bytes(), second.read_bytes())
            self.assertEqual(manifest["quickstart_sha256"], hashlib.sha256(first.read_bytes()).hexdigest())
            installed = root / "Human capability Ω"
            installed.mkdir()
            with zipfile.ZipFile(first) as bundle:
                self.assertEqual(set(bundle.namelist()), {"orqevia-execution.pyz", "Start ORQEVIA.cmd",
                    "Start ORQEVIA.command", "START-HERE.txt", "SHA256SUMS", "LICENSE"})
                self.assertIsNone(bundle.testzip())
                self.assertEqual(bundle.getinfo("Start ORQEVIA.command").external_attr >> 16, 0o100755)
                bundle.extractall(installed)
            archive = installed / "orqevia-execution.pyz"
            self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(), manifest["sha256"])
            self.assertEqual((installed / "SHA256SUMS").read_text().split()[0], manifest["sha256"])
            # Execute the platform launcher from outside the extracted folder.
            launcher = (["cmd.exe", "/d", "/c", str(installed / "Start ORQEVIA.cmd"), "--check"]
                        if os.name == "nt" else ["sh", str(installed / "Start ORQEVIA.command"), "--check"])
            checked = subprocess.run(launcher, cwd=root, capture_output=True, text=True, check=True, timeout=30)
            self.assertEqual(json.loads(checked.stdout)["result"]["batches"], 12)
            with subprocess.Popen([sys.executable, "-I", "-S", str(archive), "--quick-launch", "--no-browser"],
                                  cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as process:
                try:
                    lines = queue.Queue()
                    threading.Thread(target=lambda: lines.put(process.stdout.readline()), daemon=True).start()
                    try:
                        url = lines.get(timeout=15).strip().removeprefix("Local lab: ")
                    except queue.Empty:
                        process.terminate()
                        process.wait(timeout=10)
                        self.fail("Loopback startup timed out: " + process.stderr.read()[-1000:])
                    self.assertRegex(url, r"^http://127\.0\.0\.1:[0-9]+/$")
                    opener = build_opener(ProxyHandler({}))
                    def get(suffix=""):
                        with opener.open(url + suffix, timeout=10) as response:
                            self.assertEqual(response.headers["Cache-Control"], "no-store")
                            return response.read().decode("utf-8")
                    self.assertIn("Quick Apply", get())
                    self.assertNotIn("Execution result", get())
                    result = get("?" + urlencode({"objective": "Plan batches for 937 units with 73 units per batch."}))
                    self.assertIn("13 batches", result)
                    self.assertIn("12 unused capacity units", result)
                    evidence = json.loads(base64.b64decode(re.search(r"data:application/json;base64,([A-Za-z0-9+/=]+)", result)[1]))
                    inspected = json.loads(html.unescape(re.search(r"<pre>(.*?)</pre>", result, re.S)[1]))
                    self.assertEqual(evidence, inspected)
                    self.assertEqual(evidence["result"], {"quantity": 937, "units_per_batch": 73, "batches": 13, "unused_capacity": 12})
                    self.assertEqual(validate_receipt(evidence["receipt"])["verdict"], "VALID")
                    self.assertEqual(evidence["tampered_receipt_check"]["verdict"], "INVALID")
                    self.assertEqual(evidence["receipt"]["envelope"]["verification"]["state"], "PARTIAL")
                    rejected = get("?" + urlencode({"objective": "<script>bad</script>"}))
                    self.assertIn("role='alert'", rejected)
                    self.assertNotIn("<script>", rejected)
                    self.assertNotIn("Save evidence JSON", rejected)
                    self.assertIn("13 batches", get("?quantity=937&units=73"))
                    for path in ("?objective=one&objective=two", "?objective=one&units=73", "private"):
                        with self.assertRaises(HTTPError):
                            get(path)
                    with self.assertRaises(HTTPError) as denied:
                        opener.open(Request(url, headers={"Host": "example.invalid"}), timeout=10)
                    self.assertEqual(denied.exception.code, 403)
                finally:
                    process.terminate()
                    process.wait(timeout=10)
            self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(), manifest["sha256"])
            self.assertEqual(set(p.name for p in installed.iterdir()), {"orqevia-execution.pyz", "Start ORQEVIA.cmd",
                    "Start ORQEVIA.command", "START-HERE.txt", "SHA256SUMS", "LICENSE"})

    def test_reproducible_package_and_independent_sdk_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            archive = folder / "execution.pyz"
            receipt = build(archive)
            other = folder / "repeat.pyz"
            build(other)
            self.assertEqual(archive.read_bytes(), other.read_bytes())
            self.assertEqual(receipt["sha256"], hashlib.sha256(archive.read_bytes()).hexdigest())
            with zipfile.ZipFile(archive) as z:
                self.assertEqual(set(z.namelist()), set(FILES) | {"__main__.py"})
                self.assertIsNone(z.testzip())
                for name in FILES:
                    self.assertEqual(z.read(name), (ROOT / name).read_bytes())
            # Test the delivered archive, not imports from the source checkout.
            delivered = folder / "portable launch Ω"
            delivered.mkdir()
            copied_archive = delivered / "ORQEVIA lab.pyz"
            shutil.copyfile(archive, copied_archive)
            self.assertEqual(archive.read_bytes(), copied_archive.read_bytes())
            working = folder / "clean working directory"
            working.mkdir()
            untrusted = folder / "untrusted imports"
            (untrusted / "app").mkdir(parents=True)
            (untrusted / "app" / "__init__.py").write_text(
                "raise RuntimeError('unexpected external import')\n", encoding="utf-8"
            )
            env = {**os.environ, "PYTHONPATH": str(untrusted)}
            for quantity, units in (("800", "70"), ("1", "100000"), ("100000", "1")):
                completed = subprocess.run(
                    [sys.executable, "-I", "-S", str(copied_archive), "--quantity", quantity, "--units", units],
                    cwd=working,
                    env=env,
                    capture_output=True,
                    text=True,
                    check=True,
                    timeout=30,
                )
                actual = json.loads(completed.stdout)
                self.assertEqual(actual["result"], execute(quantity, units)["result"])
                self.assertEqual(actual["receipt_check"]["verdict"], "VALID")
                self.assertEqual(validate_receipt(actual["receipt"])["verdict"], "VALID")
                self.assertEqual(actual["ledger_check"]["verdict"], "VALID")
                self.assertEqual(actual["ledger_check"]["events"], 5)
                self.assertEqual(actual["tampered_receipt_check"]["verdict"], "INVALID")
                self.assertEqual(actual["receipt"]["envelope"]["verification"]["state"], "PARTIAL")
                self.assertIsNone(actual["receipt"]["signature"])
            invalid = subprocess.run(
                [sys.executable, "-I", "-S", str(copied_archive), "--quantity", "100001"],
                cwd=working,
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertNotEqual(invalid.returncode, 0)
            self.assertEqual(invalid.stdout, "")
            self.assertEqual(list(working.iterdir()), [])
            self.assertEqual(list(delivered.iterdir()), [copied_archive])
            self.assertEqual(copied_archive.read_bytes(), archive.read_bytes())
            with self.assertRaises(FileExistsError):
                build(archive)


if __name__ == "__main__":
    unittest.main()
