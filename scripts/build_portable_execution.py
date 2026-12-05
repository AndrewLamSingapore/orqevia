"""Package the reviewed local evidence lab as a standalone Python application."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import zipfile


ROOT = Path(__file__).resolve().parents[1]
FILES = (
    "app/__init__.py",
    "app/evidence_product.py",
    "scripts/__init__.py",
    "scripts/public_execution_lab.py",
)
ENTRY = b"from scripts.public_execution_lab import main\nmain()\n"


def build(output: Path) -> dict:
    payloads = {"__main__.py": ENTRY}
    for name in FILES:
        path = ROOT / name
        if path.is_symlink() or not path.is_file():
            raise ValueError("Missing reviewed source: " + name)
        payloads[name] = path.read_bytes()
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as stream:
        try:
            with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for name, content in sorted(payloads.items()):
                    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                    info.create_system = 3
                    info.external_attr = 0o100644 << 16
                    info.compress_type = zipfile.ZIP_DEFLATED
                    archive.writestr(info, content, compresslevel=9)
        except Exception:
            stream.close()
            output.unlink(missing_ok=True)
            raise
    return {
        "schema": 1,
        "filename": output.name,
        "sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
        "source_sha256": {name: hashlib.sha256(data).hexdigest() for name, data in sorted(payloads.items())},
        "runtime": "Python 3.12+ with standard-library SQLite and zlib",
        "scope": "Synthetic local execution and unsigned evidence only; no production authority or model invocation",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    print(json.dumps(build(parser.parse_args().output), indent=2))


if __name__ == "__main__":
    main()
