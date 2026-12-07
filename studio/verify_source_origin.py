"""Verify the imported Studio source against its reviewed Git blob receipt."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main():
    receipt = json.loads((ROOT / "SOURCE-ORIGIN.json").read_text(encoding="utf-8"))
    if receipt["revision"] != "73e7cabf2aa6006a50776f6f90edf3ce23052059":
        raise SystemExit("Unexpected source revision")
    blobs = receipt["source_git_blobs"]
    if len(blobs) != 35:
        raise SystemExit("Unexpected source inventory size")
    for name, expected in blobs.items():
        target = (ROOT / name).resolve()
        if not target.is_relative_to(ROOT) or not target.is_file():
            raise SystemExit(f"Missing or invalid source path: {name}")
        raw = target.read_bytes()
        actual = hashlib.sha1(
            b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw,
            usedforsecurity=False,
        ).hexdigest()
        if actual != expected:
            raise SystemExit(f"Transferred source differs: {name}")
    print(f"Verified {len(blobs)} transferred Studio source files")


if __name__ == "__main__":
    main()
