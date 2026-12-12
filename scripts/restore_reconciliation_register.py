"""Recover the immutable published reconciliation register without network access."""

import gzip
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTER = ROOT / "docs/deployments/20261015-total-integration/TOTAL-RECONCILIATION-REGISTER.json"
SIZE = 5904720
SHA256 = "3f09dbb727b5a23408b1e868475090a6e3742652349a3ce1b606b2e99fc8c36f"


def read_register(archive):
    with gzip.open(archive, "rb") as stream:
        data = stream.read(SIZE + 1)
    if len(data) != SIZE or hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("Reconciliation register original byte integrity failed")
    return data


def restore_register(archive, output):
    data = read_register(archive)
    try:
        with output.open("xb") as stream:
            stream.write(data)
    except FileExistsError:
        with output.open("rb") as stream:
            existing = stream.read(SIZE + 1)
        if existing != data:
            raise ValueError("Refusing to overwrite divergent existing register")
    return output


if __name__ == "__main__":
    print(restore_register(REGISTER.with_suffix(".json.gz"), REGISTER))
