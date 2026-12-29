"""Synchronize only canonical main and explicitly approved public release tags.

The invoking workflow must supply an authorized remote and run on main.
No force, deletion, credentials, or production runtime changes.
"""

from __future__ import annotations

import re
import subprocess
import sys

MAIN = "refs/heads/main"
TAGS = ("refs/tags/portable-v0.1.0", "refs/tags/portable-v0.2.0")


def git(*args: str) -> str:
    return subprocess.check_output(["git", *args], text=True, timeout=90).strip()


def remote_refs(remote: str) -> dict[str, str]:
    result = {}
    for line in git("ls-remote", "--refs", remote, MAIN, *TAGS).splitlines():
        sha, ref = line.split()
        if ref not in (MAIN, *TAGS) or ref in result or not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise ValueError("Invalid mirror ref response")
        result[ref] = sha
    return result


def sync(remote: str, expected_main: str) -> dict[str, str]:
    if remote not in ("gitee", "atomgit"):
        raise ValueError("Unapproved mirror remote")
    if not re.fullmatch(r"[0-9a-f]{40}", expected_main):
        raise ValueError("Invalid canonical source revision")
    if git("rev-parse", "HEAD") != expected_main:
        raise ValueError("Checkout does not match approved main revision")
    source = {MAIN: expected_main}
    source.update({ref: git("rev-parse", "--verify", ref) for ref in TAGS})
    before = remote_refs(remote)
    for ref in TAGS:
        if ref in before and before[ref] != source[ref]:
            raise ValueError(f"Existing mirror tag conflict: {ref}")
    # A regular push refuses non-fast-forward main updates and tag replacement.
    # No force or deletion flags. A partial remote failure is never a PASS.
    if before.get(MAIN) != source[MAIN]:
        git("push", remote, f"HEAD:{MAIN}")
    missing = [ref for ref in TAGS if ref not in before]
    if missing:
        git("push", remote, *(f"{ref}:{ref}" for ref in missing))
    after = remote_refs(remote)
    if after != source:
        raise ValueError("Mirror read-back does not match canonical refs")
    return after


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: sync_portable_mirror.py REMOTE EXPECTED_MAIN_SHA")
    for name, revision in sync(sys.argv[1], sys.argv[2]).items():
        print(f"Verified {sys.argv[1]} {name}: {revision}")
