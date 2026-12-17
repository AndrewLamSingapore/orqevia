"""Static fail-closed deployment contract for the isolated runtime candidate."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_optional_runtime_features_and_profile_default_off():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "ORQEVIA_QUEUE_CONCURRENCY: ${ORQEVIA_QUEUE_CONCURRENCY:-1}" in compose
    assert "ORQEVIA_LOCAL_ADMISSION_MODE: ${ORQEVIA_LOCAL_ADMISSION_MODE:-golden_n1}" in compose
    assert "OLLAMA_NUM_PARALLEL: ${OLLAMA_NUM_PARALLEL:-1}" in compose
    assert "ORQEVIA_CONTEXT_PACKS_ENABLED: ${ORQEVIA_CONTEXT_PACKS_ENABLED:-0}" in compose
    assert "ORQEVIA_SKILL_PACKS_ENABLED: ${ORQEVIA_SKILL_PACKS_ENABLED:-0}" in compose
    assert "ORQEVIA_MEASURED_COMPUTE_PROFILE: ${ORQEVIA_MEASURED_COMPUTE_PROFILE:-}" in compose
    assert "ORQEVIA_MEASURED_COMPUTE_PROFILE_SHA256: ${ORQEVIA_MEASURED_COMPUTE_PROFILE_SHA256:-}" in compose


def test_explicit_admission_guards_reach_prime_container():
    prime_service = (ROOT / "docker-compose.yml").read_text(encoding="utf-8").split("  interface:", 1)[0]
    for name in (
        "ORQEVIA_BACKEND_MEMORY_RECEIPT",
        "ORQEVIA_SSD_THERMAL_ENFORCE",
        "ORQEVIA_SSD_THERMAL_POLICY",
        "ORQEVIA_SSD_THERMAL_POLICY_SHA256",
        "ORQEVIA_SSD_THERMAL_RECEIPT",
    ):
        assert f"      {name}: ${{{name}:-}}" in prime_service


def test_canonical_backend_and_interface_explicitly_disable_unrestricted_access():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    # Match each service block independently; a closed backend is not enough.
    import re
    for name in ("backend", "interface"):
        block = re.search(rf"^  {name}:\\s*\\n(.*?)(?=^  \\S|\\Z)", compose, re.M | re.S)
        assert block is not None
        assert re.findall(r"^      ORQEVIA_OPEN_ACCESS: (.*)$", block.group(1), re.M) == ['"0"']
        assert re.findall(r"^      ORQEVIA_PWA_ACCESS_MODE: (.*)$", block.group(1), re.M) == ['"pairing"']


def test_isolated_qualification_explicitly_requires_pairing():
    compose = (ROOT / "deploy/compose.isolated-qualification.yml").read_text(encoding="utf-8")
    assert '      ORQEVIA_OPEN_ACCESS: "0"' in compose
    assert '      ORQEVIA_PWA_ACCESS_MODE: "pairing"' in compose
