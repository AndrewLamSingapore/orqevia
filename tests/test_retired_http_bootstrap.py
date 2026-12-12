"""Keep the retired HTTP bootstrap out of the canonical deployment."""

import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_retired_http_bootstrap_is_not_deployable():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert not re.search(r"^  trust-bootstrap:\s*$", compose, re.MULTILINE)
    assert not re.search(r"(?<!\d)8081(?!\d)", compose)
    assert "    restart: always" in compose
    assert "  interface:" in compose
    assert "  backend:" in compose
    assert "/run/orqevia-tls/server.crt" in compose
    assert "/run/orqevia-tls/server.key" in compose
