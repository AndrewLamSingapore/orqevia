# Historical reconciliation register storage

The 15 October 2026 register is historical evidence, not current status authority.
Only its storage representation changes: `TOTAL-RECONCILIATION-REGISTER.json.gz`.
The original report, evidence hashes, parked-work decision and all classifications
remain unchanged. The uncompressed published bytes are 5,904,720 bytes,
SHA-256 `3f09dbb727b5a23408b1e868475090a6e3742652349a3ce1b606b2e99fc8c36f`,
Git blob `cb5bdcd059ae2171cbc670efb91b8534148b4425`.

[Original JSON at the pinned revision](https://github.com/AndrewLamSingapore/orqevia/blob/456a1dcc716a86d5b501f4991040f854120c97eb/docs/deployments/20261015-total-integration/TOTAL-RECONCILIATION-REGISTER.json).

For consumers that follow the original relative JSON path (including the historical
parked-work record), recover the exact original bytes locally before opening it:

```sh
python scripts/restore_reconciliation_register.py
```

Run from the repository root. The command verifies the original byte count and
SHA-256 before writing; it refuses to overwrite divergent existing content.
The recovered file is untracked; do not commit it. The original report and
parked-work reference remain historical records rather than being rewritten.
No claim of transparent compatibility with arbitrary external consumers is made.

The regression test verifies all 9,684 items, all classification counts,
1,666 source records, and the unchanged original evidence hash, plus exact
offline restoration. No network is required for recovery.
