"""Stage only reviewed public lab sources; never package the private runtime."""

from pathlib import Path
import argparse
import shutil

ROOT = Path(__file__).resolve().parents[1]
METADATA = """[build-system]
requires = ["setuptools>=77"]
build-backend = "setuptools.build_meta"

[project]
name = "orqevia-execution-lab"
version = "0.1.0"
description = "ORQEVIA bounded synthetic execution and unsigned evidence laboratory"
requires-python = ">=3.12,<3.13"
license = "MIT"
license-files = ["LICENSE"]
dependencies = []
[project.urls]
Homepage = "https://authority-engine-app.vercel.app/orqevia"
Repository = "https://github.com/AndrewLamSingapore/orqevia"
[project.scripts]
orqevia-lab = "orqevia_execution_lab.lab:main"
[tool.setuptools]
packages = ["orqevia_execution_lab"]
"""


def stage(destination: Path):
    destination.mkdir(parents=True, exist_ok=False)
    package = destination / "orqevia_execution_lab"
    package.mkdir()
    (package / "__init__.py").write_text('"""Bounded public execution laboratory."""\n', encoding="utf-8")
    for source, target in (
        ("app/evidence_product.py", "evidence_product.py"),
        ("scripts/public_execution_lab.py", "lab.py"),
    ):
        path = ROOT / source
        if path.is_symlink() or not path.is_file():
            raise ValueError("Missing reviewed source")
        content = path.read_text(encoding="utf-8")
        if target == "lab.py":
            old = "from app.evidence_product import"
            if content.count(old) != 1:
                raise ValueError("Unexpected SDK import")
            content = content.replace(old, "from .evidence_product import")
        (package / target).write_text(content, encoding="utf-8")
    shutil.copyfile(ROOT / "LICENSE", destination / "LICENSE")
    (destination / "pyproject.toml").write_text(METADATA, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    stage(parser.parse_args().output)
