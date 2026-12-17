"""Synthetic CLI regression tests; never contact a provider or live Docker."""

from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "read-only-deepseek.ps1"
SHELL = shutil.which("pwsh") or shutil.which("powershell")


def dry_run(repo, path):
    if not SHELL:
        pytest.skip("PowerShell runtime not installed")
    return subprocess.run(
        [
            SHELL,
            "-NoProfile",
            "-NonInteractive",
            "-File",
            str(SCRIPT),
            "-RepoPath",
            str(repo),
            "-Question",
            "Synthetic review",
            "-Path",
            path,
            "-DryRun",
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


@pytest.mark.parametrize("args", [[], ["-Path", "review.md"], ["-ApproveExternalReview"]])
def test_external_review_requires_explicit_scope_and_approval(tmp_path, args):
    if not SHELL:
        pytest.skip("PowerShell runtime not installed")
    (tmp_path / "review.md").write_text("synthetic review", encoding="utf-8")
    result = subprocess.run(
        [
            SHELL,
            "-NoProfile",
            "-NonInteractive",
            "-File",
            str(SCRIPT),
            "-RepoPath",
            str(tmp_path),
            "-Question",
            "Synthetic review",
            "-ConfigPath",
            str(tmp_path / "missing-config.toml"),
            *args,
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode != 0
    assert "External review requires explicit" in result.stderr
    assert "Codex config not found" not in result.stderr


def test_operations_default_is_observation():
    source = (ROOT / "scripts" / "orqevia.ps1").read_text(encoding="utf-8")
    assert '[string]$Action = "status"' in source
    assert "Ambiguous backend recovery identity" in source
    assert "Ambiguous model recovery identity" in source


def test_review_accepts_regular_nested_file(tmp_path):
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    (repo / "docs" / "example.md").write_text("synthetic data", encoding="utf-8")
    result = dry_run(repo, "docs/example.md")
    assert result.returncode == 0, result.stderr
    assert "DRY RUN" in result.stdout


@pytest.mark.parametrize("candidate", ["../repo-other/example.md", ".env", "large.md"])
def test_review_denies_outside_secret_or_oversized_file(tmp_path, candidate):
    repo = tmp_path / "repo"
    repo.mkdir()
    other = tmp_path / "repo-other"
    other.mkdir()
    (other / "example.md").write_text("synthetic data", encoding="utf-8")
    (repo / ".env").write_text("synthetic data", encoding="utf-8")
    (repo / "large.md").write_bytes(b"x" * 1048577)
    result = dry_run(repo, candidate)
    assert result.returncode != 0
    assert "DRY RUN" not in result.stdout


def test_review_denies_redirected_file(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    outside = tmp_path / "example.md"
    outside.write_text("synthetic data", encoding="utf-8")
    try:
        (repo / "example.md").symlink_to(outside)
    except OSError:
        pytest.skip("Symlinks unavailable under current test authority")
    result = dry_run(repo, "example.md")
    assert result.returncode != 0
    assert "DRY RUN" not in result.stdout


def test_retired_benchmark_is_not_an_active_release_entrypoint():
    assert not (ROOT / "benchmarks" / "run_endpoint.py").exists()
    assert (ROOT / "benchmarks" / "portfolio-v2.json").is_file()
    assert (ROOT / "benchmarks" / "run_production_entrypoint.py").is_file()
    workflow = (ROOT / ".github/workflows/release-acceptance.yml").read_text(encoding="utf-8")
    assert "run_production_entrypoint.py --cases 50" in workflow
    assert "ORQEVIA_REGISTRY_V1_ENABLED" not in workflow
    assert "error.code==307" in workflow
    assert "/pwa/?view=console" in workflow
