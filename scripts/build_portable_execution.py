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
    write_archive(output, payloads)
    return {
        "schema": 1,
        "filename": output.name,
        "sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
        "source_sha256": {name: hashlib.sha256(data).hexdigest() for name, data in sorted(payloads.items())},
        "runtime": "Python 3.12+ with standard-library SQLite and zlib",
        "scope": "Synthetic local execution and unsigned evidence only; no production authority or model invocation",
    }


def write_archive(output: Path, payloads: dict[str, bytes], *, executable=()) -> None:
    """Write a deterministic archive atomically with an exclusive destination."""
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as stream:
        try:
            with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for name, content in sorted(payloads.items()):
                    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                    info.create_system = 3
                    info.external_attr = (0o100755 if name in executable else 0o100644) << 16
                    info.compress_type = zipfile.ZIP_DEFLATED
                    archive.writestr(info, content, compresslevel=9)
        except Exception:
            stream.close()
            output.unlink(missing_ok=True)
            raise


WINDOWS_LAUNCH = """@echo off
setlocal
cd /d "%~dp0"
where python.exe >nul 2>nul
if errorlevel 1 goto py
if "%~1"=="--check" goto check_python
python.exe -I -S "orqevia-execution.pyz" --quick-launch
goto finish
:check_python
python.exe -I -S "orqevia-execution.pyz" --quantity 800 --units 70
exit /b %errorlevel%
:py
where py.exe >nul 2>nul
if errorlevel 1 goto missing
if "%~1"=="--check" goto check_py
py.exe -3 -I -S "orqevia-execution.pyz" --quick-launch
goto finish
:check_py
py.exe -3 -I -S "orqevia-execution.pyz" --quantity 800 --units 70
exit /b %errorlevel%
:missing
echo Python 3.12 or newer is required. See START-HERE.txt.
exit /b 1
:finish
set "result=%errorlevel%"
if not "%result%"=="0" pause
exit /b %result%
""".replace("\n", "\r\n").encode("ascii")

POSIX_LAUNCH = """#!/bin/sh
set -eu
cd -- "$(dirname -- "$0")"
if command -v python3.12 >/dev/null 2>&1; then
    python=python3.12
elif command -v python3 >/dev/null 2>&1; then
    python=python3
else
    printf '%s\n' 'Python 3.12 or newer is required. See START-HERE.txt.' >&2
    exit 1
fi
if [ "${1:-}" = "--check" ]; then
    exec "$python" -I -S orqevia-execution.pyz --quantity 800 --units 70
fi
exec "$python" -I -S orqevia-execution.pyz --quick-launch
""".encode("ascii")

START_HERE = """ORQEVIA — Human Capability Accelerator
Quick Install • Quick Launch • Quick Apply (bounded local laboratory)

1. Verify the release ZIP against its published SHA-256, then extract it.
   A trusted Python 3.12+ installation with SQLite and zlib is required.
   Obtain Python from https://www.python.org/downloads/ if needed.
   No administrator rights, package installation or account is required by ORQEVIA.
2. Open Start ORQEVIA.cmd on Windows, or Start ORQEVIA.command on macOS.
   On Linux, run: sh "Start ORQEVIA.command"
   If the OS blocks a script, do not bypass security warnings; instead use:
     python -I -S orqevia-execution.pyz --quick-launch
   (Use python3.12 or py -3.12 where appropriate.)
   Keep the terminal open; use its local URL if the browser does not open.
3. Change the two numbers in the sample objective, Apply and verify,
   then Save evidence JSON. Unsupported objectives are rejected.
4. Stop with Ctrl+C. Remove the extracted folder to remove the lab.
   Saved evidence files remain yours.

This is a synthetic batch calculation with real unsigned PARTIAL evidence,
not the private ORQEVIA runtime, live agent execution or production authority.
""".encode("utf-8")


def build_quickstart(output: Path, archive: Path) -> dict:
    """Bundle the reviewed application with two thin offline launchers."""
    # Build from the actual reviewed app, not an arbitrary archive supplied by a caller.
    receipt = build(archive)
    payloads = {
        "orqevia-execution.pyz": archive.read_bytes(),
        "Start ORQEVIA.cmd": WINDOWS_LAUNCH,
        "Start ORQEVIA.command": POSIX_LAUNCH,
        "START-HERE.txt": START_HERE,
        "LICENSE": (ROOT / "LICENSE").read_text(encoding="utf-8").encode("utf-8"),
        "SHA256SUMS": (receipt["sha256"] + "  orqevia-execution.pyz\n").encode("ascii"),
    }
    write_archive(output, payloads, executable=("Start ORQEVIA.command",))
    return {**receipt, "quickstart_filename": output.name,
            "quickstart_sha256": hashlib.sha256(output.read_bytes()).hexdigest()}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--quickstart-output", type=Path, help="Also build a zero-install launcher ZIP.")
    args = parser.parse_args()
    result = build_quickstart(args.quickstart_output, args.output) if args.quickstart_output else build(args.output)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
