"""Distribute one canonical UI implementation; never hand-edit consumer copies."""

import argparse
import hashlib
import json
import re
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "clients/pwa/feedback"
FILES = (
    "model.mjs",
    "model.d.mts",
    "web.mjs",
    "react.mjs",
    "react.d.mts",
    "native.mjs",
    "native.d.mts",
    "feedback.css",
    "verify.mjs",
)


def sync(destination):
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    # A consumer must point to published, committed source bytes.
    subprocess.run(
        ["git", "diff", "--exit-code", "HEAD", "--", str(SOURCE.relative_to(ROOT))],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    tracked = set(
        subprocess.check_output(["git", "ls-files", "clients/pwa/feedback"], cwd=ROOT, text=True).splitlines()
    )
    if any(str((SOURCE / name).relative_to(ROOT)) not in tracked for name in FILES):
        raise ValueError("Commit canonical feedback sources before distribution")
    versions = re.findall(r"^export const VERSION = '([0-9]+\.[0-9]+\.[0-9]+)';$", (SOURCE / "model.mjs").read_text(encoding="utf-8"), re.M)
    if len(versions) != 1:
        raise ValueError("Canonical feedback version is missing or ambiguous")
    destination = Path(destination).resolve()
    if destination == SOURCE.resolve() or destination.is_relative_to(SOURCE.resolve()):
        raise ValueError("Consumer must be separate from canonical source")
    destination.mkdir(parents=True, exist_ok=True)
    digests = {}
    for name in FILES:
        raw = (SOURCE / name).read_bytes()
        digests[name] = hashlib.sha256(raw).hexdigest()
        shutil.copyfile(SOURCE / name, destination / name)
    manifest = {
        "version": versions[0],
        "repository": "AndrewLamSingapore/orqevia",
        "sourceRevision": revision,
        "sourcePath": "clients/pwa/feedback",
        "generated": True,
        "files": digests,
    }
    (destination / "SOURCE.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    print(json.dumps(sync(parser.parse_args().destination)))
