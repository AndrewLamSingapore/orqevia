"""Offline configuration preflight exercise for isolated CSD secret and database configuration.

No network calls, secret values, environment changes, or deployment authority.
This verifies required configuration presence only, not operational readiness.
"""

import json
import os
import sys
from collections.abc import Mapping

REQUIRED = (
    "ORQEVIA_SECRET_KEY",
    "POSTGRES_DB",
    "POSTGRES_USER",
    "POSTGRES_PASSWORD",
    "POSTGRES_HOST",
)


def check_config(env: Mapping[str, str]) -> dict:
    issues = []
    for name in REQUIRED:
        value = env.get(name, "")
        if not value.strip():
            issues.append({"variable": name, "reason": "missing or blank"})
        elif name == "ORQEVIA_SECRET_KEY" and len(value) < 50:
            issues.append({"variable": name, "reason": "shorter than 50 characters"})
    port = env.get("POSTGRES_PORT", "5432")
    if not port.isascii() or not port.isdecimal() or len(port) > 5 or not 1 <= int(port) <= 65535:
        issues.append({"variable": "POSTGRES_PORT", "reason": "invalid TCP port"})
    return {
        "status": "PASS" if not issues else "FAIL",
        "scope": "offline configuration shape only",
        "issues": issues,
    }


def main() -> int:
    report = check_config(os.environ)
    print(json.dumps(report, sort_keys=True))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
