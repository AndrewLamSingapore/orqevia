import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from scripts.sync_portable_mirror import MAIN, TAGS, sync


def command(*args):
    return subprocess.check_output(["git", *args], text=True, stderr=subprocess.DEVNULL).strip()


class MirrorSyncTest(unittest.TestCase):
    def setUp(self):
        self.old = Path.cwd()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(os.chdir, self.old)
        root = Path(self.tmp.name)
        local = root / "source"
        local.mkdir()
        os.chdir(local)
        command("init", "-b", "main")
        command("config", "user.name", "Fixture")
        command("config", "user.email", "fixture@example.invalid")
        Path("file").write_text("one")
        command("add", "file")
        command("commit", "-m", "one")
        command("tag", "-a", "portable-v0.1.0", "-m", "release one")
        Path("file").write_text("two")
        command("commit", "-am", "two")
        command("tag", "portable-v0.2.0")
        self.head = command("rev-parse", "HEAD")
        self.remote = root / "mirror.git"
        command("init", "--bare", str(self.remote))
        command("remote", "add", "gitee", str(self.remote))

    def test_missing_tags_and_main_exact_readback(self):
        result = sync("gitee", self.head)
        self.assertEqual(result[MAIN], self.head)
        for tag in TAGS:
            self.assertEqual(result[tag], command("rev-parse", tag))
        self.assertEqual(sync("gitee", self.head), result)

    def test_conflicting_existing_tag_denied_without_mutation(self):
        command("push", "gitee", f"HEAD:{TAGS[0]}")
        before = command("ls-remote", "--refs", "gitee")
        with self.assertRaisesRegex(ValueError, "tag conflict"):
            sync("gitee", self.head)
        self.assertEqual(command("ls-remote", "--refs", "gitee"), before)

    def test_wrong_revision_denied_before_write(self):
        with self.assertRaisesRegex(ValueError, "Checkout"):
            sync("gitee", "0" * 40)
        self.assertEqual(command("ls-remote", "--refs", "gitee"), "")


if __name__ == "__main__":
    unittest.main()
