import hashlib
import json
import os
from pathlib import Path
from uuid import UUID

from app.gateway_receipts import read_calculation, record_calculation
from app.integration_records import TenantStore


def require(condition):
    if not condition:
        raise RuntimeError("receipt service qualification failed")


require(os.geteuid() != 0)
root = Path(os.environ["STATE_DIRECTORY"])
require(root.is_dir() and root.stat().st_uid == os.geteuid())
require(root.stat().st_mode & 0o777 == 0o700)
tenant = UUID("50000000-0000-4000-8000-000000000001")
request = UUID("50000000-0000-4000-8000-000000000002")
store = TenantStore(tenant, root / "synthetic.sqlite3")
store.path.touch(mode=0o600, exist_ok=True)
require(store.path.stat().st_mode & 0o777 == 0o600)
record, replay = record_calculation(store, request, 800, 70)
require(record == read_calculation(store, request))
require(record["result"]["batches"] == 12)
digest = hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()
print(json.dumps({"record_sha256": digest, "replay": replay, "uid": os.geteuid()}, sort_keys=True), flush=True)
