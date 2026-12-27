"""Resolve the real Compose model without containers, credentials or billing."""

import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_cloud_candidate_resolved_configuration():
    if not shutil.which("docker"):
        pytest.skip("Docker CLI unavailable")
    probe = subprocess.run(["docker", "compose", "version"], capture_output=True, check=False)
    if probe.returncode:
        pytest.skip("Docker Compose unavailable")
    env = {key: os.environ[key] for key in ("PATH", "HOME", "SYSTEMROOT") if key in os.environ}
    env.update(
        {
            "OLLAMA_IMAGE": "ollama/ollama:synthetic",
            "CADDY_IMAGE": "caddy:synthetic",
            "CLOUDFLARED_IMAGE": "cloudflare/cloudflared:synthetic",
            "ORQEVIA_SPINE_TOKEN": "synthetic-fixture-only",
            "ORQEVIA_CLOUD_DATA_VOLUME": "synthetic-cloud-state",
            "ORQEVIA_CLOUD_MODEL_VOLUME": "synthetic-cloud-models",
            "ORQEVIA_BIND_ADDRESS": "0.0.0.0",
            "ORQEVIA_INTERFACE_BIND_ADDRESS": "0.0.0.0",
            "ORQEVIA_HIGGSFIELD_API_KEY_FILE": "/not-an-approved-key",
            "ORQEVIA_HIGGSFIELD_CATALOG_DIR": "/not-an-approved-catalog",
            "ORQEVIA_HF_TOKEN_FILE": "/not-an-approved-token",
            "ORQEVIA_FRONTIER_API_KEY": "not-an-approved-provider",
            "PORTFOLIO_RELAY_URL": "https://example.invalid",
            "PORTFOLIO_RELAY_CONSUMER_TOKEN": "synthetic-fixture-only",
            "ORQEVIA_OPEN_ACCESS": "1",
            "ORQEVIA_PWA_ACCESS_MODE": "open",
            "ORQEVIA_LOCAL_ONLY": "0",
            "ORQEVIA_DAILY_COST_USD": "1000",
            "ORQEVIA_MAX_JOB_COST_USD": "1000",
            "ORQEVIA_LOCAL_INTELLIGENCE_URL": "http://host.docker.internal:8150",
        }
    )
    command = [
        "docker",
        "compose",
        "--env-file",
        os.devnull,
        "-p",
        "synthetic-cloud",
        "-f",
        "docker-compose.yml",
        "-f",
        "deploy/compose.cloud-candidate.yml",
    ]
    result = subprocess.run(
        command + ["--profile", "*", "config", "--format", "json"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    model = json.loads(result.stdout)
    services = model["services"]
    backend = services["backend"]
    interface = services["interface"]
    assert not backend.get("depends_on")
    assert not backend.get("profiles")
    assert set(services["ollama"]["profiles"]) == {"inference", "model-check"}
    assert services["model-init"]["profiles"] == ["model-check"]
    assert services["model-init"]["environment"]["ORQEVIA_LOCAL_ONLY"] == "1"
    assert services["ollama"]["environment"]["OLLAMA_NO_CLOUD"] == "1"
    assert services["ollama"]["environment"]["OLLAMA_MODELS"] == "/root/.ollama/models"
    model_mounts = services["ollama"]["volumes"]
    assert len(model_mounts) == 1
    assert model_mounts[0]["type"] == "volume"
    assert model_mounts[0]["source"] == "orqevia-ollama-data"
    assert model_mounts[0]["target"] == "/root/.ollama"
    assert model_mounts[0]["read_only"] is True
    assert model_mounts[0]["volume"]["nocopy"] is True
    assert not services["model-init"].get("volumes")
    for service in (backend, interface):
        assert all(p["host_ip"] == "127.0.0.1" for p in service["ports"])
        assert service["environment"]["ORQEVIA_OPEN_ACCESS"] == "0"
        assert service["environment"]["ORQEVIA_PWA_ACCESS_MODE"] == "pairing"
        assert service["environment"]["ORQEVIA_LOCAL_ONLY"] == "1"
        assert service["environment"]["ORQEVIA_LOCAL_INTELLIGENCE_URL"] == ""
    assert backend["environment"]["PORTFOLIO_RELAY_URL"] == ""
    assert backend["environment"]["PORTFOLIO_RELAY_CONSUMER_TOKEN"] == ""
    assert backend["environment"]["ORQEVIA_FRONTIER_API_KEY"] == ""
    for service in (backend, interface):
        assert "ORQEVIA_DAILY_COST_USD" not in service["environment"]
        assert "ORQEVIA_MAX_JOB_COST_USD" not in service["environment"]
    assert backend["environment"]["ORQEVIA_HIGGSFIELD_ENABLED"] == "0"
    assert model["volumes"]["orqevia-data"]["name"] == "synthetic-cloud-state"
    assert model["volumes"]["orqevia-ollama-data"]["name"] == "synthetic-cloud-models"
    assert all(model["volumes"][key]["external"] for key in ("orqevia-data", "orqevia-ollama-data"))
    assert model["secrets"]["higgsfield_api_key"]["file"].endswith("deploy/unconfigured-higgsfield-key")
    mounts = {v["target"]: v for v in backend["volumes"]}
    assert mounts["/run/secrets/hf_token"]["source"].endswith("deploy/unconfigured-hf-token")
    assert mounts["/run/orqevia-inputs"]["source"].endswith("deploy/unconfigured-media-inputs")
    default = subprocess.run(
        command + ["config", "--services"], cwd=ROOT, env=env, capture_output=True, text=True, check=True, timeout=30
    )
    assert default.stdout.split() == ["backend"]
